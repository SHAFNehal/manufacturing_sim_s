"""Console entry points for interactive local work."""
import argparse
import json
from getpass import getpass

from . import Assistant, Profile, Project, Provider
from .providers import HOME, ENDPOINTS


def main():
    parser = argparse.ArgumentParser(prog="manufacturing-sim-s")
    parser.add_argument("interface", choices=["ai", "mcp", "app"])
    parser.add_argument("action", nargs="?", choices=["configure", "providers", "chat", "open", "build"])
    parser.add_argument("target", nargs="?")
    parser.add_argument("--profile", default="default")
    args = parser.parse_args()
    if args.interface == "app":
        from .desktop import launch
        return launch(window=False)
    if args.interface == "mcp":
        from .mcp_server import server
        return server.run()
    if args.action == "providers":
        print(*ENDPOINTS, sep="\n")
        print("Saved profiles", [f.stem for f in (HOME / "profiles").glob("*.json")])
        return
    if args.action == "configure":
        kind = input("Provider " + str(list(ENDPOINTS)) + " > ")
        profile = Profile(kind, input("Model ID > "), input("API base URL (blank for default) > "),
                          offline=input("Allow remote data transmission? [y/N] ") != "y",
                          vision=input("Vision model? [y/N] ") == "y")
        from dataclasses import replace
        token = getpass("API key (blank for environment or local) > ")
        caps = Provider(profile, token=token or None).check()
        caps["vision"] = caps["vision"] and profile.vision
        replace(profile, **caps).save(args.profile, token)
        print(caps)
        return
    if args.action in ("open", "build") and not args.target:
        parser.error("Specify a project ID or drawing file.")
    if not args.action:
        return parser.print_help()
    ai = Assistant(adapter=Provider(Profile.load(args.profile)))
    if args.action == "open":
        project = Project.open(args.target)
    elif args.action == "build":
        project = ai.from_image(args.target)
    else:
        project = ai.from_text(input("Describe your line > "))
    while True:
        print(project.name, project.draft.to_dict(), *project.draft.review().issues, sep="\n")
        command = input("Change, preview, run, ask, scenario, addon, optimize or quit > ").strip()
        if command == "quit":
            return
        if command == "preview":
            print(project.preview())
        elif command == "ask":
            print(project.ask(input("Question > "), ai))
        elif command == "scenario":
            project = project.scenario(request=input("Change for the alternative > "), assistant=ai)
        elif command == "optimize":
            from . import optimize
            proposal = optimize.propose(project, ai, input("Objective, settings and limits > "))
            print(proposal)
            if "plan" in proposal and input("Approve this experiment? [y/N] ") == "y":
                project.approve(proposal["revision"])
                print(optimize.run(project, proposal))
        elif command == "addon":
            from . import addons
            proposal = addons.generate(ai, project, input("Describe the missing feature > "))
            if "advice" in proposal:
                print(proposal["advice"])
                continue
            info = addons.manage(project, "create", spec=proposal)
            print(info)
            if input("Trust this rule, test and enable locally? [y/N] ") == "y":
                addons.manage(project, "enable", proposal["name"], approved_hash=info["hash"])
        elif command == "run":
            if input("Approve this model for an eight-hour run at seed 42? [y/N] ") == "y":
                project.approve()
                analyze = input("Send metrics and equipment names to this model for AI analysis? [y/N] ")
                result = project.run(analyst=ai if analyze.lower() == "y" else None)
                if hasattr(result, "ai_analysis"):
                    print(json.dumps(result.ai_analysis, indent=2, ensure_ascii=False))
                print(project.root / "runs")
        else:
            ai.revise(project, command)
