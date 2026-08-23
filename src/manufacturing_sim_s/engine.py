"""Isolated SimPy execution engine used internally by :class:`Plant`."""

from __future__ import annotations

from collections.abc import Generator, Mapping, Sequence
from typing import Any

import numpy as np
import simpy

from .components import (
    AGV,
    Buffer,
    Forklift,
    Machine,
    Part,
    PhysicalComponent,
    Product,
    Sink,
    Source,
    Worker,
    reset_part_ids,
)
from .exceptions import RoutingError, SimulationError
from .metrics import (
    BufferMetrics,
    MachineMetrics,
    MetricsCollector,
    SourceMetrics,
    TimeWeightedValue,
    TransporterMetrics,
    WorkerMetrics,
)
from .routing import RouteDecision


class SimulationEngine:
    """Create and execute all transient state for one Plant run."""

    def __init__(self, plant: Any, duration: float, seed: int | None, event_log: bool) -> None:
        self.plant = plant
        self.duration = duration
        self.seed = seed
        self.event_log_enabled = event_log
        self.env = simpy.Environment()
        self.rng = np.random.default_rng(seed)
        self.metrics = MetricsCollector()
        self.metrics.event_log_enabled = event_log
        self.parts: list[Part] = []
        self.completed: list[Part] = []
        self.scrapped: list[Part] = []
        self.worker_resources: dict[Worker, simpy.Resource] = {}
        self.transporter_resources: dict[AGV | Forklift, simpy.Resource] = {}
        self.machine_resources: dict[Machine, simpy.Resource] = {}
        self.buffer_spaces: dict[Buffer, simpy.Container | None] = {}
        self.positions: dict[PhysicalComponent, tuple[float, float]] = {}
        self.preacquired_machines: dict[Part, tuple[Machine, Any]] = {}
        self.buffer_entry_times: dict[tuple[Part, Buffer], float] = {}
        self._initialize_runtime()

    def _initialize_runtime(self) -> None:
        reset_part_ids()
        for component in self.plant.components:
            self.positions[component] = component.center
            if isinstance(component, Worker):
                self.worker_resources[component] = simpy.Resource(self.env, capacity=1)
                self.metrics.workers[component.name] = WorkerMetrics()
            elif isinstance(component, (AGV, Forklift)):
                self.transporter_resources[component] = simpy.Resource(self.env, capacity=1)
                self.metrics.transporters[component.name] = TransporterMetrics()
            elif isinstance(component, Machine):
                self.machine_resources[component] = simpy.Resource(
                    self.env, capacity=component.capacity
                )
                self.metrics.machines[component.name] = MachineMetrics()
            elif isinstance(component, Buffer):
                tracker = TimeWeightedValue(capacity=component.capacity)
                self.metrics.buffers[component.name] = BufferMetrics(tracker)
                self.buffer_spaces[component] = (
                    None
                    if component.capacity is None
                    else simpy.Container(
                        self.env,
                        capacity=component.capacity,
                        init=component.capacity,
                    )
                )
            elif isinstance(component, Source):
                self.metrics.sources[component.name] = SourceMetrics()

    def run(self) -> Any:
        """Run source processes until the event queue drains."""
        sources = [item for item in self.plant.components if isinstance(item, Source)]
        self.env.process(self._mark_scheduled_cutoff())
        for source in sources:
            self.env.process(self._generate(source))
        self.env.run()
        elapsed = float(self.env.now)
        self.metrics.wip.finalize(elapsed)
        for values in self.metrics.machines.values():
            values.queue.finalize(elapsed)
        for values in self.metrics.buffers.values():
            values.occupancy.finalize(elapsed)
        from .results import SimulationResult

        return SimulationResult(
            plant=self.plant,
            scheduled_duration=self.duration,
            elapsed_time=elapsed,
            seed=self.seed,
            parts=self.parts,
            completed_parts=self.completed,
            scrapped_parts=self.scrapped,
            metrics=self.metrics,
            event_log_enabled=self.event_log_enabled,
            simpy_environment=self.env,
            simpy_resources={
                "machines": self.machine_resources,
                "workers": self.worker_resources,
                "transporters": self.transporter_resources,
                "buffer_spaces": self.buffer_spaces,
            },
        )

    def _mark_scheduled_cutoff(self) -> Generator[Any, Any, None]:
        """Keep the clock open through the schedule and mark inactive Machines IDLE."""
        yield self.env.timeout(self.duration)
        for values in self.metrics.machines.values():
            if values.state_timeline[-1][1] == "STARVED":
                values.state_timeline.append((float(self.env.now), "IDLE"))

    def _set_machine_state(self, values: MachineMetrics, state: str) -> None:
        """Record a Machine state, translating post-cutoff starvation to IDLE."""
        if state == "STARVED" and self.env.now >= self.duration:
            state = "IDLE"
        if values.state_timeline[-1][1] != state:
            values.state_timeline.append((float(self.env.now), state))

    def _products_for_source(self, source: Source) -> tuple[list[Product], list[float]]:
        inferred = [
            product
            for product in self.plant.products
            if next(
                (item for item in product.route if isinstance(item, PhysicalComponent)),
                None,
            )
            is source
        ]
        selection: list[Product]
        weights: list[float]
        if source.products is None:
            selection = inferred
            weights = [1.0] * len(selection)
        elif isinstance(source.products, Product):
            selection = [source.products]
            weights = [1.0]
        elif isinstance(source.products, Mapping):
            selection = [self._resolve_product(item) for item in source.products]
            weights = [float(value) for value in source.products.values()]
        else:
            selection = [self._resolve_product(item) for item in source.products]
            weights = [1.0] * len(selection)
        if source.product_mix:
            selection = [self._resolve_product(item) for item in source.product_mix]
            weights = [float(value) for value in source.product_mix.values()]
        if not selection:
            raise SimulationError(f"Source {source.name} has no Product assigned or routed from it.")
        if any(value < 0 for value in weights) or sum(weights) <= 0:
            raise SimulationError(f"Source {source.name} product mix weights must be nonnegative.")
        probabilities = np.asarray(weights, dtype=float)
        probabilities /= probabilities.sum()
        return selection, probabilities.tolist()

    def _resolve_product(self, value: Product | str) -> Product:
        if isinstance(value, Product):
            return value
        matches = [product for product in self.plant.products if product.name == value]
        if len(matches) != 1:
            raise SimulationError(f"Product name {value!r} is not uniquely configured.")
        return matches[0]

    def _generate(self, source: Source) -> Generator[Any, Any, None]:
        products, probabilities = self._products_for_source(source)
        source_metrics = self.metrics.sources[source.name]
        while self.env.now < self.duration:
            source_metrics.batches_released += 1
            for _ in range(source.batch_size):
                product = products[int(self.rng.choice(len(products), p=probabilities))]
                source_metrics.units_released += 1
                source_metrics.product_mix[product.name] = (
                    source_metrics.product_mix.get(product.name, 0) + 1
                )
                part = Part(
                    product=product,
                    created_time=self.env.now,
                    current_location=source,
                    attributes=dict(product.attributes),
                )
                physical_route = [
                    item for item in product.route if isinstance(item, PhysicalComponent)
                ]
                part.route_index = product.route.index(source)
                part.record(self.env.now, "created", resource=source.name, product=product.name)
                self.metrics.log(
                    self.env.now,
                    "created",
                    part_id=part.part_id,
                    product=product.name,
                    resource=source.name,
                )
                self.parts.append(part)
                self.metrics.wip.update(self.env.now, self.metrics.wip.value + 1)
                self.env.process(self._flow(part))
            delay = source.arrivals.sample(self.rng)
            if delay <= 0:
                raise SimulationError(
                    f"Source {source.name} sampled a nonpositive interarrival time; use a positive value."
                )
            if self.env.now + delay >= self.duration:
                return
            yield self.env.timeout(delay)

    def _resolve_next(self, part: Part) -> tuple[PhysicalComponent | None, int]:
        route = part.product.route
        override = part.attributes.pop("_route_override", None)
        if override is not None:
            candidates = [i for i, candidate in enumerate(route) if candidate is override]
            if not candidates:
                raise RoutingError(
                    f"Structured route continuation {override.name} is absent from Product route."
                )
            return override, candidates[-1]
        index = part.route_index + 1
        if index >= len(route):
            raise RoutingError(
                f"Part {part.part_id} reached the end of Product {part.product.name} route "
                "without reaching a Sink."
            )
        item = route[index]
        if isinstance(item, PhysicalComponent):
            return item, index
        if not isinstance(item, RouteDecision):
            raise RoutingError(f"Unsupported route item {type(item).__name__}.")
        destination = item.choose(part, self.rng)
        if destination is None:
            return None, index
        candidates = [i for i, candidate in enumerate(route) if candidate is destination]
        if not candidates:
            raise RoutingError(
                f"Structured route chose {destination.name}, which is absent from Product route."
            )
        forward = [i for i in candidates if i > index]
        if destination is part.current_location:
            destination_index = part.route_index
        elif forward:
            destination_index = forward[0]
        else:
            destination_index = candidates[-1]
        return destination, destination_index

    def _flow(self, part: Part) -> Generator[Any, Any, None]:
        pending: tuple[PhysicalComponent | None, int] | None = None
        buffer_reserved = False
        while True:
            current = part.current_location
            if isinstance(current, Sink):
                self._complete(part, current)
                return
            if isinstance(current, Machine):
                pending, buffer_reserved = yield from self._process_machine(part, current)
            else:
                pending = self._resolve_next(part)
                buffer_reserved = False
                destination, _ = pending
                if isinstance(destination, Buffer):
                    buffer_reserved = yield from self._reserve_buffer(part, destination)
                elif isinstance(current, Buffer) and isinstance(destination, Machine):
                    yield from self._reserve_machine_from_buffer(part, current, destination)
            destination, destination_index = pending
            if destination is None:
                self._scrap(part)
                return
            if destination is current:
                part.record(self.env.now, "rework", resource=current.name)
                self.metrics.log(
                    self.env.now,
                    "rework",
                    part_id=part.part_id,
                    product=part.product.name,
                    resource=current.name,
                )
                continue
            yield from self._transport(part, current, destination)
            part.current_location = destination
            part.route_index = destination_index
            if isinstance(destination, Buffer):
                if not buffer_reserved:
                    yield from self._reserve_buffer(part, destination)
                tracker = self.metrics.buffers[destination.name].occupancy
                tracker.update(self.env.now, tracker.value + 1)
                self.buffer_entry_times[(part, destination)] = float(self.env.now)
                part.record(self.env.now, "buffer_enter", resource=destination.name)
                self.metrics.log(
                    self.env.now,
                    "buffer_enter",
                    part_id=part.part_id,
                    product=part.product.name,
                    resource=destination.name,
                    queue_value=tracker.value,
                )

    def _reserve_buffer(self, part: Part, buffer: Buffer) -> Generator[Any, Any, bool]:
        spaces = self.buffer_spaces[buffer]
        if spaces is None:
            return False
        start = self.env.now
        yield spaces.get(1)
        wait = self.env.now - start
        if wait > 0:
            self._add_wait(part, "buffer", wait, buffer.name)
        return True

    def _reserve_machine_from_buffer(
        self, part: Part, buffer: Buffer, machine: Machine
    ) -> Generator[Any, Any, None]:
        """Keep a Part in an explicit Buffer until a Machine slot is available."""
        resource = self.machine_resources[machine]
        request = resource.request()
        start = self.env.now
        yield request
        wait = self.env.now - start
        if wait:
            self._add_wait(part, "machine", wait, machine.name)
        self.preacquired_machines[part] = (machine, request)

    def _leave_buffer(self, part: Part, buffer: Buffer) -> None:
        tracker = self.metrics.buffers[buffer.name].occupancy
        tracker.update(self.env.now, max(0, tracker.value - 1))
        spaces = self.buffer_spaces[buffer]
        if spaces is not None:
            spaces.put(1)
        entered = self.buffer_entry_times.pop((part, buffer), self.env.now)
        self.metrics.buffers[buffer.name].waits.append(self.env.now - entered)
        part.record(self.env.now, "buffer_exit", resource=buffer.name)
        self.metrics.log(
            self.env.now,
            "buffer_exit",
            part_id=part.part_id,
            product=part.product.name,
            resource=buffer.name,
            queue_value=tracker.value,
        )

    def _process_machine(
        self, part: Part, machine: Machine
    ) -> Generator[Any, Any, tuple[tuple[PhysicalComponent | None, int], bool]]:
        resource = self.machine_resources[machine]
        values = self.metrics.machines[machine.name]
        preacquired = self.preacquired_machines.pop(part, None)
        if preacquired is not None:
            reserved_machine, request = preacquired
            if reserved_machine is not machine:
                raise SimulationError(
                    f"Part {part.part_id} reserved {reserved_machine.name} but arrived at {machine.name}."
                )
            values.queue_waits.append(0.0)
        else:
            queued_at = self.env.now
            request = resource.request()
            queued = not request.triggered
            if queued:
                values.queue.update(self.env.now, values.queue.value + 1)
                part.record(self.env.now, "machine_queue_enter", resource=machine.name)
            yield request
            queue_wait = self.env.now - queued_at
            values.queue_waits.append(queue_wait)
            if queued:
                values.queue.update(self.env.now, max(0, values.queue.value - 1))
                part.record(self.env.now, "machine_queue_exit", resource=machine.name)
            if queue_wait:
                self._add_wait(part, "machine", queue_wait, machine.name)

        worker_requests: list[tuple[Worker, simpy.events.Event]] = []
        workers = machine.workers
        worker_wait_start = self.env.now
        if workers:
            self._set_machine_state(values, "WAITING_FOR_WORKER")
            worker_requests = [
                (worker, self.worker_resources[worker].request()) for worker in workers
            ]
            yield simpy.events.AllOf(self.env, [event for _, event in worker_requests])
            resource_wait = self.env.now - worker_wait_start
            if resource_wait:
                self._add_wait(part, "worker", resource_wait, machine.name)
            travel_processes = [
                self.env.process(
                    self._move_worker(worker, machine.center, loaded=False, part=part)
                )
                for worker in workers
            ]
            if travel_processes:
                before_travel = self.env.now
                yield simpy.events.AllOf(self.env, travel_processes)
                approach = self.env.now - before_travel
                if approach:
                    self._add_wait(part, "worker_approach", approach, machine.name)
            values.waiting_for_worker_time += self.env.now - worker_wait_start

        base_time = machine.time_for(part.product.name).sample(self.rng)
        processing_time = base_time / max(1, len(workers))
        self._set_machine_state(values, "PROCESSING")
        start = self.env.now
        part.record(
            start,
            "processing_start",
            resource=machine.name,
            duration=processing_time,
            workers=[worker.name for worker in workers],
        )
        self.metrics.log(
            start,
            "processing_start",
            part_id=part.part_id,
            product=part.product.name,
            resource=machine.name,
            duration=processing_time,
        )
        yield self.env.timeout(processing_time)
        values.processing_time += processing_time
        part.processing_time += processing_time
        for worker in workers:
            stats = self.metrics.workers[worker.name]
            stats.operating_time += processing_time
            stats.active_time += processing_time
        part.record(self.env.now, "processing_end", resource=machine.name)
        self.metrics.log(
            self.env.now,
            "processing_end",
            part_id=part.part_id,
            product=part.product.name,
            resource=machine.name,
        )
        for worker, worker_request in worker_requests:
            self.worker_resources[worker].release(worker_request)

        pending = self._resolve_next(part)
        buffer_reserved = False
        destination, _ = pending
        if isinstance(destination, Buffer):
            block_start = self.env.now
            buffer_reserved = yield from self._reserve_buffer(part, destination)
            blocked = self.env.now - block_start
            if blocked:
                values.blocked_time += blocked
                if values.state_timeline[-1][1] != "BLOCKED":
                    values.state_timeline.append((float(block_start), "BLOCKED"))
        resource.release(request)
        self._set_machine_state(values, "STARVED")
        return pending, buffer_reserved

    def _transport(
        self,
        part: Part,
        origin: PhysicalComponent,
        destination: PhysicalComponent,
    ) -> Generator[Any, Any, None]:
        connection = self.plant.connection(origin, destination)
        if connection is None:
            raise RoutingError(f"No connection exists for {origin.name} -> {destination.name}.")
        if isinstance(connection.transporter, AGV):
            yield from self._transport_agv(part, origin, destination, connection.transporter)
        elif isinstance(connection.transporter, Forklift):
            assert connection.worker is not None
            yield from self._transport_forklift(
                part, origin, destination, connection.worker, connection.transporter
            )
        elif connection.worker is not None:
            yield from self._transport_manual(part, origin, destination, connection.worker)
        else:
            raise RoutingError(f"Connection {connection.name} has no movement resource.")

    def _transport_manual(
        self,
        part: Part,
        origin: PhysicalComponent,
        destination: PhysicalComponent,
        worker: Worker,
    ) -> Generator[Any, Any, None]:
        resource = self.worker_resources[worker]
        requested = self.env.now
        request = resource.request()
        yield request
        queue_wait = self.env.now - requested
        if queue_wait:
            self._add_wait(part, "worker", queue_wait, worker.name)
        approach_start = self.env.now
        yield from self._move_worker(worker, origin.center, loaded=False, part=part)
        approach = self.env.now - approach_start
        if approach:
            self._add_wait(part, "worker_approach", approach, worker.name)
        if isinstance(origin, Buffer):
            self._leave_buffer(part, origin)
        start = self.env.now
        distance = self.plant.distance(origin, destination)
        yield from self._move_worker(worker, destination.center, loaded=True, part=part)
        travel_time = self.env.now - start
        self._record_material_move(part, origin, destination, distance, travel_time, worker.name)
        resource.release(request)

    def _transport_agv(
        self,
        part: Part,
        origin: PhysicalComponent,
        destination: PhysicalComponent,
        agv: AGV,
    ) -> Generator[Any, Any, None]:
        resource = self.transporter_resources[agv]
        requested = self.env.now
        request = resource.request()
        yield request
        queue_wait = self.env.now - requested
        if queue_wait:
            self._add_wait(part, "agv", queue_wait, agv.name)
        approach_start = self.env.now
        yield from self._move_transporter(agv, origin.center, loaded=False, part=part)
        approach = self.env.now - approach_start
        if approach:
            self._add_wait(part, "agv_approach", approach, agv.name)
        if isinstance(origin, Buffer):
            self._leave_buffer(part, origin)
        reserved_start = requested + queue_wait
        start = self.env.now
        distance = self.plant.distance(origin, destination)
        yield from self._move_transporter(agv, destination.center, loaded=True, part=part)
        travel_time = self.env.now - start
        self.metrics.transporters[agv.name].reserved_time += self.env.now - reserved_start
        self._record_material_move(part, origin, destination, distance, travel_time, agv.name)
        resource.release(request)

    def _transport_forklift(
        self,
        part: Part,
        origin: PhysicalComponent,
        destination: PhysicalComponent,
        worker: Worker,
        forklift: Forklift,
    ) -> Generator[Any, Any, None]:
        worker_request = self.worker_resources[worker].request()
        forklift_request = self.transporter_resources[forklift].request()
        requested = self.env.now
        yield simpy.events.AllOf(self.env, [worker_request, forklift_request])
        queue_wait = self.env.now - requested
        if queue_wait:
            self._add_wait(part, "forklift_resource", queue_wait, forklift.name)
        reserved_start = self.env.now
        approach_start = self.env.now
        yield from self._move_worker(
            worker, self.positions[forklift], loaded=False, part=part
        )
        yield from self._move_forklift_with_worker(
            forklift, worker, origin.center, loaded=False, part=part
        )
        approach = self.env.now - approach_start
        if approach:
            self._add_wait(part, "forklift_approach", approach, forklift.name)
        if isinstance(origin, Buffer):
            self._leave_buffer(part, origin)
        start = self.env.now
        distance = self.plant.distance(origin, destination)
        yield from self._move_forklift_with_worker(
            forklift, worker, destination.center, loaded=True, part=part
        )
        travel_time = self.env.now - start
        self.metrics.transporters[forklift.name].reserved_time += self.env.now - reserved_start
        self._record_material_move(part, origin, destination, distance, travel_time, forklift.name)
        self.worker_resources[worker].release(worker_request)
        self.transporter_resources[forklift].release(forklift_request)

    def _move_worker(
        self,
        worker: Worker,
        destination: tuple[float, float],
        *,
        loaded: bool,
        part: Part,
    ) -> Generator[Any, Any, None]:
        origin = self.positions[worker]
        distance = self.plant.distance(origin, destination)
        duration = distance / worker.speed
        kind = "loaded" if loaded else "empty"
        path = {
            "start": float(self.env.now),
            "end": float(self.env.now + duration),
            "from_position": origin,
            "to_position": destination,
            "loaded": loaded,
            "part_id": part.part_id,
        }
        self.metrics.workers[worker.name].path.append(path)
        self.metrics.log(
            self.env.now,
            f"worker_{kind}_move_start",
            part_id=part.part_id,
            product=part.product.name,
            resource=worker.name,
            from_position=origin,
            to_position=destination,
            duration=duration,
            distance=distance,
        )
        if duration:
            yield self.env.timeout(duration)
        self.positions[worker] = destination
        stats = self.metrics.workers[worker.name]
        if loaded:
            stats.loaded_distance += distance
        else:
            stats.empty_distance += distance
        stats.travel_time += duration
        stats.active_time += duration

    def _move_transporter(
        self,
        transporter: AGV | Forklift,
        destination: tuple[float, float],
        *,
        loaded: bool,
        part: Part,
    ) -> Generator[Any, Any, None]:
        origin = self.positions[transporter]
        distance = self.plant.distance(origin, destination)
        duration = distance / transporter.speed
        path = {
            "start": float(self.env.now),
            "end": float(self.env.now + duration),
            "from_position": origin,
            "to_position": destination,
            "loaded": loaded,
            "part_id": part.part_id,
        }
        stats = self.metrics.transporters[transporter.name]
        stats.path.append(path)
        self.metrics.log(
            self.env.now,
            "transporter_loaded_move_start" if loaded else "transporter_empty_move_start",
            part_id=part.part_id,
            product=part.product.name,
            resource=transporter.name,
            from_position=origin,
            to_position=destination,
            duration=duration,
            distance=distance,
        )
        if duration:
            yield self.env.timeout(duration)
        self.positions[transporter] = destination
        if loaded:
            stats.loaded_distance += distance
        else:
            stats.empty_distance += distance
        stats.travel_time += duration
        stats.active_motion_time += duration

    def _move_forklift_with_worker(
        self,
        forklift: Forklift,
        worker: Worker,
        destination: tuple[float, float],
        *,
        loaded: bool,
        part: Part,
    ) -> Generator[Any, Any, None]:
        origin = self.positions[forklift]
        start = self.env.now
        yield from self._move_transporter(
            forklift, destination, loaded=loaded, part=part
        )
        duration = self.env.now - start
        distance = self.plant.distance(origin, destination)
        self.positions[worker] = destination
        stats = self.metrics.workers[worker.name]
        if loaded:
            stats.loaded_distance += distance
        else:
            stats.empty_distance += distance
        stats.travel_time += duration
        stats.active_time += duration
        stats.path.append(
            {
                "start": float(start),
                "end": float(self.env.now),
                "from_position": origin,
                "to_position": destination,
                "loaded": loaded,
                "part_id": part.part_id,
                "combined_with": forklift.name,
            }
        )

    def _record_material_move(
        self,
        part: Part,
        origin: PhysicalComponent,
        destination: PhysicalComponent,
        distance: float,
        duration: float,
        resource: str,
    ) -> None:
        part.travel_distance += distance
        part.transport_time += duration
        part.record(
            self.env.now,
            "transport_end",
            resource=resource,
            from_location=origin.name,
            to_location=destination.name,
            duration=duration,
            distance=distance,
        )
        self.metrics.log(
            self.env.now,
            "transport_end",
            part_id=part.part_id,
            product=part.product.name,
            resource=resource,
            from_location=origin.name,
            to_location=destination.name,
            duration=duration,
            distance=distance,
        )
        key = (origin.name, destination.name, part.product.name)
        flow = self.metrics.flow.setdefault(
            key,
            {"trips": 0.0, "distance_per_trip": distance, "total_distance": 0.0},
        )
        flow["trips"] += 1
        flow["total_distance"] += distance

    def _add_wait(self, part: Part, category: str, duration: float, resource: str) -> None:
        duration = float(duration)
        part.waiting_time += duration
        part.waiting_by_category[category] = part.waiting_by_category.get(category, 0.0) + duration
        part.record(
            self.env.now,
            "wait_end",
            resource=resource,
            category=category,
            duration=duration,
        )
        self.metrics.log(
            self.env.now,
            "wait_end",
            part_id=part.part_id,
            product=part.product.name,
            resource=resource,
            category=category,
            duration=duration,
        )

    def _complete(self, part: Part, sink: Sink) -> None:
        part.completion_time = float(self.env.now)
        part.record(self.env.now, "completed", resource=sink.name)
        self.completed.append(part)
        self.metrics.wip.update(self.env.now, max(0, self.metrics.wip.value - 1))
        self.metrics.completed_timeline.append((self.env.now, len(self.completed)))
        self.metrics.log(
            self.env.now,
            "completed",
            part_id=part.part_id,
            product=part.product.name,
            resource=sink.name,
        )

    def _scrap(self, part: Part) -> None:
        part.scrapped_time = float(self.env.now)
        part.record(self.env.now, "scrapped", reason=part.scrap_reason or "routing decision")
        self.scrapped.append(part)
        self.metrics.wip.update(self.env.now, max(0, self.metrics.wip.value - 1))
        self.metrics.scrap_timeline.append((self.env.now, len(self.scrapped)))
        self.metrics.log(
            self.env.now,
            "scrapped",
            part_id=part.part_id,
            product=part.product.name,
            reason=part.scrap_reason or "routing decision",
        )
