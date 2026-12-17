"""Optional live smoke test. Only send the built-in classroom prompt and synthetic image."""
import argparse
import io
import json
import time

from PIL import Image, ImageDraw

from manufacturing_sim_s.ai import Assistant, Profile, Provider


def check(profile_name, adapter=None):
    profile = None if adapter else Profile.load(profile_name)
    provider = adapter or Provider(profile)
    start = time.monotonic()
    capabilities = provider.check()
    assistant = Assistant(adapter=provider)
    notes = ("Bracket line, 80 by 40 ft. A source releases a bracket every 60 seconds. "
             "It starts at (2, 10), passes through a mill at (30, 10), and ships at (60, 10). "
             "All footprints are 6 by 6 feet. Use direct handoffs. "
             "Leave the missing mill processing time out. Ask for it during review.")
    if capabilities["vision"]:
        picture = Image.new("RGB", (800, 400), "white")
        draw = ImageDraw.Draw(picture)
        draw.rectangle((0, 0, 799, 399), outline="black", width=3)
        for name, x in (("Input", 20), ("Mill", 300), ("Ship", 600)):
            draw.rectangle((x, 240, x + 60, 300), outline="black", width=2)
            draw.text((x + 6, 258), name, fill="black")
        for x, end in ((80, 300), (360, 600)):
            draw.line((x, 270, end, 270), fill="black", width=2)
            draw.polygon([(end, 270), (end - 10, 265), (end - 10, 275)], fill="black")
        buffer = io.BytesIO()
        picture.save(buffer, "PNG")
        project = assistant.from_image(buffer.getvalue(), instructions=notes)
    else:
        project = assistant.from_text(notes)
    review = project.inspect()
    missing = [issue["path"] for issue in review["issues"] if issue["path"].endswith(".processing_time")]
    if len(missing) != 1:
        raise ValueError(f"Review {project.name}. Expected one unanswered cycle time.")
    project.edit({missing[0]: 45})
    project.preview()
    return {"provider": profile_name, "capabilities": capabilities, "project": project.name,
            "questions": review["questions"], "seconds": round(time.monotonic() - start, 2)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile")
    args = parser.parse_args()
    print(json.dumps(check(args.profile), indent=2))
