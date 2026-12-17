---
description: Download 23 standalone Jupyter notebooks for production planning, simulation and manufacturing systems.
---

# Course labs

Start with a single machine or jump to a production decision. Each title downloads a student notebook with a runnable model, an experiment and a question to answer.

Open the file in Jupyter or upload it to [Google Colab](https://colab.research.google.com/). Run the cells in order. Labs 1–15 check for the simulator at startup. Labs 16–23 use a local kernel with the AI extra installed. For local setup, follow [Getting started](getting-started.md).


## Foundations

| Notebook | Experiment |
| --- | --- |
| [01 · Python and SimPy](labs/student/Lab_01_Introduction_to_SimPy.ipynb) | Build a first production line and slow down one machine. |
| [02 · Single machine](labs/student/Lab_02_Single_Machine.ipynb) | Compare shared and separate labor roles. |
| [03 · Parallel capacity](labs/student/Lab_03_Two_Machines.ipynb) | Determine when a second machine reduces queues. |

## Layout and material handling

| Notebook | Experiment |
| --- | --- |
| [04 · Plant baseline](labs/student/Lab_04_Plant_Baseline.ipynb) | Trace material movement with a from-to matrix. |
| [05 · Layout redesign](labs/student/Lab_05_Layout_Redesign.ipynb) | Reduce travel while maintaining output. |
| [06 · Material handling](labs/student/Lab_06_Material_Handling.ipynb) | Compare manual carrying with a forklift and driver. |

## Experiments and design

| Notebook | Experiment |
| --- | --- |
| [07 · Variability](labs/student/Lab_07_Variability.ipynb) | Use ten replications to quantify uncertainty. |
| [08 · Product mix](labs/student/Lab_08_Multiple_Product_Types.ipynb) | Measure how two products compete for shared machines. |
| [09 · Design project](labs/student/Lab_09_Final_Project_Student.ipynb) | Defend a proposed layout with baseline comparisons. |

## Advanced simulation

| Notebook | Experiment |
| --- | --- |
| [10 · Industrial operations](labs/student/Lab_10_Industrial_Operations.ipynb) | Test a WIP cap under failures, setups and shift breaks. |
| [11 · Fleet optimization](labs/student/Lab_11_Spatial_Routing_and_Optimization.ipynb) | Compare dispatch rules and search for lower lead time. |
| [12 · Policy control](labs/student/Lab_12_ML_and_RL_Control.ipynb) | Compare a shortest-queue policy with static routing. |

## Operations and economics

| Notebook | Experiment |
| --- | --- |
| [13 · Orders and batches](labs/student/Lab_13_Orders_and_Batches.ipynb) | Meet rush deadlines without stranding a partial oven batch. |
| [14 · Traffic and charging](labs/student/Lab_14_Traffic_and_Charging.ipynb) | Measure the value of a second charging plug. |
| [15 · Economics and OEE](labs/student/Lab_15_Economics_and_Assessment.ipynb) | Audit costs and assess a design across five matched runs. |

## Teaching with the labs

The [student guide](student-guide.md) describes what to submit. The [instructor guide](instructor-guide.md) covers reference results, grading and notebook regeneration. Labs 13–15 use the [operations study](operations-study.md) with a shared starting seed of 4380.

## AI and local extensions

Use a fresh local kernel from `uv sync --extra ai`. Start with the [desktop guide](assistant.md). The examples use prepared responses and temporary projects. No API key is required. Submit the baseline, one controlled change and a conclusion supported by the measured difference.

- [16 Guided Simulation](labs/student/Lab_16_Guided_Simulation.ipynb)
- [17 Sketch Review](labs/student/Lab_17_Sketch_Review.ipynb)
- [18 Model Providers](labs/student/Lab_18_Model_Providers.ipynb)
- [19 Evidence](labs/student/Lab_19_Evidence.ipynb)
- [20 Optimization](labs/student/Lab_20_Optimization.ipynb)
- [21 Extension](labs/student/Lab_21_Extension.ipynb)
- [22 Equipment Rule](labs/student/Lab_22_Equipment_Rule.ipynb)
- [23 Reusable Addons](labs/student/Lab_23_Reusable_Addons.ipynb)
