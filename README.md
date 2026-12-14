# CoilCAD

CoilCAD is a terminal app for designing single-layer cylindrical air-core inductors. Change the coil dimensions directly or give it an inductance target and let it search over turns and pitch. View the coil in 3D and export the CadQuery solid as a STEP file.

![CoilCAD start screen](docs/images/coilcad_start.png)

## Run it

From the repository root in PowerShell, using Python 3.14 as tested on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m coilcad
```

Open **Design** to edit the geometry or **Target** to search for a coil within a given length. **Verify** reports the checks on the solid. Open the live 3D view with **Ctrl+O** and export STEP with **Ctrl+S**.

![Live 3D view of the coil](docs/images/coilcad_3dview.png)

## Assistant

The design tools work offline. To use the optional Mistral assistant, press **Ctrl+E** and enter your API key, or set `MISTRAL_API_KEY` before launch. The app saves the key in plain text only if you opt in to remembering it. Session logs are stored locally under `sessions/`.

The assistant turns requests into tool calls. The tools calculate the inductance, build the coil, and check its geometry. A design can pass those checks even if the assistant misunderstood the request.

![An assistant edit and the resulting geometry checks](docs/images/coilcad_chat_assistant.png)

## Example and checks

For the starting coil in `examples/start_B.json`, the target below gives 16 turns at 0.928 mm pitch. Wheeler's formula gives 2.926 µH. The ring-sum estimate gives about 2.81 µH, outside the requested 5% band. CoilCAD uses Wheeler for acceptance.

```powershell
.\.venv\Scripts\python.exe -m coilcad design --start examples/start_B.json --target 3uH --tol 5 --max-extent 25mm
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m bench.run_baseline
```

The structured baseline passed 26 of 26 cases. In one run per condition, Mistral Small 4 passed 19 of 26 without verifier feedback and 20 of 26 with it. No failed first submission was recovered by feedback. The same tasks informed tool changes between runs, so these results describe this task set.

The inductance estimates apply at low frequencies and omit leads, self-capacitance, and skin effect. Physical accuracy still needs validation against a measured coil.

[Method](docs/METHOD.md) · [Benchmark results](docs/RESULTS.md) · [References](docs/SOURCES.md) · [Measurement guide](docs/MEASURE_YOUR_COIL.md)
