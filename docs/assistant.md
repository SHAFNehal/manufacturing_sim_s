# Desktop app and optional AI support

The desktop app runs the same simulation engine as the [Python library](getting-started.md). Try the guided machining line, edit its settings, run a simulation and inspect the report without connecting a model.

AI support is built in. Connect a local or commercial model to draft a layout from a drawing, propose a [custom add-on](addons.md) or interpret recorded results. You review the model and decide which changes to run.

## Download the application

Check [GitHub Releases](https://github.com/SHAFNehal/manufacturing_sim_s/releases) for a desktop build. The macOS development bundle has passed a local worker check. Windows installation and live provider tests remain pending. Installers appear there after a maintainer publishes a desktop release.

- **Windows** — Run SimulatorSetup.exe and open Manufacturing Simulator from the Start menu.
- **macOS** — Open Simulator.dmg, copy Manufacturing Simulator into Applications and open it.
- **Linux or development checkout** — Run the following commands from the repository.

```sh
uv sync --locked --extra desktop
uv run --no-sync manufacturing-sim-s app
```

The desktop launcher opens a local browser tab. Use **Open browser** to reopen it, **Project folder** to find saved results and **Quit** to stop the service. In a terminal use Ctrl+C to stop it.

## Build a plant without AI

Choose **Create plant manually**. Enter floor dimensions and equipment coordinates, define products and use **Fill handoffs** in the connections table. Review each direct transfer and assign workers or vehicles where needed. Add [assembly orders and inventory](production-planning.md) before **Save and review**. **Edit plant** reopens the tables. Changing a model requires fresh approval.

## Try a guided example

Select **Try an example**. The drawing and the initial interpretation are prepared. The simulator runs on your computer, including when disconnected from the internet.

![Machining facility sketch with material flow and an unknown milling cycle](assets/sketch.svg)

1. Review the mill location against the [sample sketch](assets/sketch.svg). The rectangle begins 11 m from the left wall and 4 m from the bottom. Check that Output sits higher than the mill, at (24, 8) m.
2. Choose **Use prepared answers** for a single mill slot and a 0.75 minute processing time.
3. Switch between **Original** and **Reconstructed**. The preview shows distances in feet. The plant is 30 m wide, about 98.43 ft.
4. Set the shift length to 0.25 hours. Review the defaults, check the approval box and run.
5. Expect 15 shipments. Watch the replay and open the report. The simulator completes outstanding work after arrivals stop.

## Connect a model

Open **AI settings**. Select the provider and enter the exact model ID available on your computer or account. **Test and connect** sends small capability checks for JSON responses and tool calls. With image support enabled, a synthetic color image also checks vision. These requests may incur provider charges. The profile is saved on success.

| Service | Setup |
| --- | --- |
| Ollama | Start your local service. Choose **Find local Ollama models** and select a model in the Model ID field. |
| OpenAI | Choose openai and enter your API key. |
| Anthropic | Choose anthropic and enter a Claude model ID and API key. |
| Google | Choose gemini and enter the model name without a models/ prefix. |
| LM Studio, llama.cpp or private endpoint | Choose openai_compatible and supply the base URL including the API prefix such as http://127.0.0.1:1234/v1. |

Enable remote transmission only when you intend to share project data with that provider. Keys use the operating system credential manager. The standard commercial endpoints can also read OPENAI_API_KEY, ANTHROPIC_API_KEY and GEMINI_API_KEY. Remote connections require HTTPS. The local profile only accepts loopback addresses. Verify the privacy configuration of the model service itself.

For a text-only model, clear the image capability checkbox and select **Describe a plant**. When using a vision model, upload PNG, JPEG or WebP under 12 MiB and 24 megapixels. Convert CAD or PDF drawings to a top-down image first. Include a scale, labels, route arrows, processing times and the equipment used to move parts.

Try this prompt.

> Receiving, milling and shipping share one AGV. Parts arrive every minute. The mill takes 45 seconds per part. Use the annotated building dimensions. Ask me about anything unclear.

Inspect the model's interpretation. When scale is missing, supply the width or height of the building. With one dimension the app preserves the floor rectangle's aspect ratio. Perspective photos and approximate sketches can distort travel distances. Check the reconstructed footprints, speeds and route assignments before relying on results.

## Configure production machines

In **Create plant manually**, select a profile such as CNC in **Components**. Enter a base processing time of zero if the cuts already account for all cutting time. Assign a worker ID, enter load and unload times and select **unattended** to let the worker leave during processing. Review [profile fields and units](machines.md#desktop-ai-and-mcp) before approving the draft. Try the [two-spindle comparison](tutorials/machine-tending.md) to check the expected timing.

## Set the operating window

**Shift length** times **Shifts** sets the arrival window. Under **Working hours and flow limits**, daily machine availability sets a repeating on-shift window starting at midnight. Set 24 hours for continuous operation. The work-in-process limit controls how many parts enter the system at once.

The optional production target assesses shipments. Under **Advanced settings**, set a seed, warm-up in seconds and timeout. Keep **Record replay** checked to watch the run. For repeated runs, compare the replication means and intervals with the first-run report.

## Interpret the results

Connect a model under **AI settings**. A text-only model works for this step. In **Approve and run**, select **Generate AI analysis after simulation**, then approve the run. The checkbox resets after each run. Leave it unchecked to run without requesting an interpretation. **Show bottleneck evidence** works without a connected model.

The selected provider receives recorded metrics, equipment names, illustrative costs, custom metrics and any shipment target. This step excludes drawings, layout files and conversation history. A remote provider may charge for the request. Choose a local model for confidential results.

**Latest results** and **View report** show an executive summary, possible causes, recommended improvements, financial implications and suggested experiments. **Download results** includes the interpretation and its evidence under `ai_analysis`. The project archive includes these files.

Each section cites simulator values. A citation confirms that a metric exists. It cannot establish that the model's explanation is correct. For example, a long queue at the mill may reflect a busy machine or a pickup delay. Compare queue time with transporter utilization, then test a capacity change against the same arrival stream. Verify cost assumptions before making a purchase.

With replications, the summary cites a replication mean. Machine and cost tables describe the first run. The simulator saves measured results before requesting analysis. If the model fails, the run remains available. Cancelling during interpretation stops the analysis and keeps the completed simulation.

## Compare designs

Run a baseline. Use **Copy as new design** to preserve the original and change a single operating assumption. For example, under **Manual fields**, enter `components.mill.capacity` with a value of 2. Review the design and approve the paired comparison. The app repeats both designs with matched seeds and reports a 95% interval for their difference. Download the synchronized replay for the first matched pair.

Use **Explore design options** for a bounded experiment. Inspect the objective, constraints, settings and maximum number of runs. The simulator evaluates all listed combinations and repeats the best feasible choice with fresh seeds. The ranking applies to the tested choices. Economic results use illustrative library cost assumptions. Deterministic scenarios can produce zero-width intervals.

## Connect an AI assistant

From the repository, run `uv sync --extra ai`. Configure your MCP client to launch the local console script in stdio mode. Replace the example path with the absolute executable path. Windows users should use the executable under .venv/Scripts.

```json
{
  "mcpServers": {
    "manufacturing": {
      "command": "/absolute/path/to/.venv/bin/manufacturing-sim-s",
      "args": ["mcp"]
    }
  }
}
```

Ask the client to use get_plant_schema, create_draft, review_draft and preview_layout. Confirm the revision and settings before run_simulation. Your external assistant controls which data reaches its model. For a saved interpretation, explicitly authorize the client to set `analyst_profile` on `run_simulation` to the name of a configured profile. This sends the metrics to that separate provider. The server can access projects in its local workspace. Use a separate MFG_HOME directory for confidential projects.

For direct terminal access, run `manufacturing-sim-s ai configure`, then `manufacturing-sim-s ai chat` or `manufacturing-sim-s ai build layout.png`. Select a saved profile with `--profile`.

To check a live profile from a checkout, run `uv run --extra ai python tools/check_ai_provider.py default`. This optional diagnostic sends a classroom example to the chosen profile and saves a draft and preview locally. Run `uv run --extra ai manufacturing-sim-s ai open PROJECT_ID` with the printed project ID to inspect the draft. The automated suite uses prepared provider replies.

## Terminal and tool reference

After configuring a profile, launch `uv run --extra ai manufacturing-sim-s ai chat`. The `run` command asks separately whether to send the metrics to the model. Enter changes in plain language or use `preview`, `run`, `ask`, `scenario`, `addon`, `optimize` and `quit`. The terminal run command requests approval for an eight-hour run with seed 42. The [Python project walkthrough](ai-projects.md) shows how to change run settings.

| MCP task | Tools |
| --- | --- |
| Discover supported inputs | `get_capabilities`, `get_plant_schema` |
| Draft and check a layout | `create_draft`, `update_draft`, `review_draft`, `validate_plant`, `preview_layout` |
| Run and find outputs | `run_simulation`, `get_results`, `export_artifacts` |
| Inspect local rules | `list_addons`, `create_addon_draft`, `review_addon` |
| Compare and optimize | `create_scenario`, `compare_scenarios`, `review_experiment`, `run_experiment` |

MCP can propose an add-on. Enable it only after reviewing it in the local interface. Confirm the exact experiment budget and design revision before asking a client to run them.

## Save and troubleshoot

Projects live under `~/.manufacturing_sim_s/projects` by default. **Export project** includes structured plant data, run records and add-on specifications. The original drawing and conversation are optional. Import restores an editable draft. Keep the ZIP for past results or reopen the original local project to browse its saved runs. Inspect exported files before sharing. A draft or report can still reveal private equipment details.

- **Cannot connect** — Check the model ID, service availability, credential manager and local or remote selection. No automatic cloud fallback occurs.
- **Drawing rejected** — Check image size, crop the plan and verify that the selected model accepts images. Try text entry if needed.
- **Review blocked** — Check the indicated field, handling resource and physical clearance. The [draft guide](plant-drafts.md) explains supported components and units.
- **Interrupted run** — Reopen the saved project. The previous completed run remains available. Shorten the duration or adjust the timeout before retrying.
- **Missing custom behavior** — Review [local add-ons](addons.md) before creating a new rule.
