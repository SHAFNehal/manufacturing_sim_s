import matplotlib.pyplot as plt

from manufacturing_sim_s import AGV, Machine, Plant, Product, Sink, Source


def visual_result():
    plant = Plant("Visual", 70, 30)
    source = Source("Source", (2, 10), 4, 4, arrivals=1000)
    machine = Machine("Machine", (22, 10), 6, 6, processing_time=10)
    sink = Sink("Sink", (45, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=20)
    product = Product("A", [source, machine, sink])
    plant.add(source, machine, sink, agv, product)
    plant.connect(source, machine, transporter=agv)
    plant.connect(machine, sink, transporter=agv)
    return plant.run(duration=1, seed=1)


def test_static_and_analytical_visualizations_render():
    result = visual_result()
    figures = [
        result.plant.visualize()[0],
        result.snapshot(at=1)[0],
        result.plot_queue_lengths()[0],
        result.plot_wip()[0],
        result.plot_cumulative_production()[0],
        result.plot_utilization()[0],
        result.plot_lead_times()[0],
        result.plot_machine_states()[0],
        result.plot_travel()[0],
        result.spaghetti_diagram()[0],
        result.worker_spaghetti_diagram()[0],
    ]
    assert all(figure.axes for figure in figures)
    legends = [axis.get_legend() for figure in figures for axis in figure.axes if axis.get_legend()]
    assert legends
    assert all(legend.get_bbox_to_anchor()._bbox.y0 > 1 for legend in legends)
    plt.close("all")


def test_animation_exports_gif_and_mp4(tmp_path):
    result = visual_result()
    result.scenario_name = "Visual / Scenario"
    artifacts = result.animate(frames=4, fps=2, output_dir=tmp_path)
    assert artifacts.gif_path.exists() and artifacts.gif_path.stat().st_size > 0
    assert artifacts.mp4_path.exists() and artifacts.mp4_path.stat().st_size > 0
    plt.close("all")
