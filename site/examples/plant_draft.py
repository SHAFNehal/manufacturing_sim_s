"""Walk through a prepared draft offline with no AI credentials."""
from pathlib import Path

import matplotlib.pyplot as plt

from manufacturing_sim_s.ai.sample import machining_draft


def main():
    directory = Path("outputs/animations")
    directory.mkdir(parents=True, exist_ok=True)
    draft = machining_draft()
    print("Prepared example. No AI service is connected.")
    for question in draft.review().questions:
        print(question)
    draft.update("components.mill.processing_time", 0.75)
    draft.update("components.mill.capacity", 1)
    draft.update("components.mill.position", [11, 4], source="confirmed")
    draft.update("components.mill.tool_wear_rate", 0.01)
    draft.save(directory / "draft.json")
    figure, _ = draft.preview()
    figure.savefig(directory / "layout.png")
    plt.close(figure)
    for issue in draft.review().issues:
        print(issue.message)
    # These answers and approval are scripted only for this worked example.
    draft.approve()
    plant = draft.build()
    plant.save_config(directory / "plant.json")
    result = plant.run(duration=600, seed=42)
    print(result.headline_metrics)
    print(result.export_html(directory / "machining.html"))
    print(result.export_report(directory / "machining_report.html"))


if __name__ == "__main__":
    main()
