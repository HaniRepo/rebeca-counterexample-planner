# Windows installation

This guide applies to the **local** `rebeca-counterexample-planner` research repository. The hardware-free Python simulation and Tkinter GUI should be usable on native Windows; **native Windows operation is not yet validated by the maintainers**. The full RMC 2.15 verification toolchain is supported by the project on **Ubuntu**, so **WSL2 + Ubuntu** is the recommended Windows route for reproducing formal verification.

| Feature | Native Windows (PowerShell) | Windows + WSL2 (Ubuntu) |
| --- | --- | --- |
| Python analytical planner | Expected to work; test locally | Recommended |
| Offline simulation and grid replay | Expected to work; test locally | Recommended |
| Tkinter desktop dashboard | Expected to work; test locally | Available via WSLg on supported systems |
| Real RMC 2.15 verification | Not validated with this project's compilation pipeline | Recommended; requires a local RMC JAR, Java and g++ |
| Yahboom/ROS 2 hardware integration | Not part of this repository | Not part of this repository |

## Option A: native Windows for simulation and dashboard

**Prerequisites:** Windows 10/11, Python 3.10+ with `tkinter` (standard Windows Python installations typically include Tcl/Tk), Git, and PowerShell. No Java, RMC, ROS 2 or robotics hardware is needed for this option.

Run in **PowerShell**:

```powershell
git clone https://github.com/hanirepo/rebeca-counterexample-planner.git
cd rebeca-counterexample-planner

py -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m tkinter
.\.venv\Scripts\rebeca-dashboard.exe
```

The `python -m tkinter` command should briefly open a small Tk test window; close it, then use the Rebeca dashboard normally. You can avoid activating the virtual environment by invoking its executables directly, as above. If `py` is not available, use `python -m venv .venv` instead.

Try the original offline animation:

```powershell
.\.venv\Scripts\rebeca-sim.exe --input examples/persistent_hazard.json --out results/demo
Start-Process .\results\demo\simulation.html
```

**Scope:** Both the dashboard without `--rmc` and this animation are **analytical demonstrations**, not RMC verification certificates. The desktop source-code previews may generate `.rebeca` files, but no real verification takes place until the RMC checker is invoked.

## Option B: WSL2 for Timed Rebeca and RMC

On **Windows 11**, open PowerShell **as Administrator**:

```powershell
wsl --install -d Ubuntu
```

Restart if Windows requests it. Open Ubuntu from the Start menu and complete first-run account setup. WSL2 on supported Windows systems can display Linux GUI applications using WSLg. If WSL is already installed, you can update it from an elevated PowerShell with `wsl --update`. See the [Microsoft WSL installation guide](https://learn.microsoft.com/windows/wsl/install) and [Linux GUI instructions](https://learn.microsoft.com/windows/wsl/tutorials/gui-apps).

Inside the **Ubuntu** terminal (not PowerShell):

```bash
sudo apt update
sudo apt install -y git python3-venv python3-tk default-jdk g++

git clone https://github.com/hanirepo/rebeca-counterexample-planner.git
cd rebeca-counterexample-planner
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install -e .
python -m unittest discover -s tests -v
rebeca-dashboard
```

To invoke real model checking, obtain **RMC 2.15** separately (it is not included in this repository), and set its actual **Linux** path:

```bash
RMC="$HOME/tools/rmc-2.15.jar"  # example; replace with your actual path
ls -l "$RMC"
rebeca-dashboard --rmc "$RMC"
```

From the dashboard, select a candidate stage and click **Verify THIS stage with RMC**, or use **Guided search (RMC)**. The generated `out.xml`, Rebeca source, verdict, state count and transition count should be inspected in the output directory. Inconclusive or failed checker runs are not safety certificates.

**Important:** Windows paths like `C:\...` do not work directly as paths to Linux programs inside WSL. Copy the JAR into the Ubuntu filesystem or use its `/mnt/c/...` mount path.

## Troubleshooting

- **`py` not found:** Use `python` in the first virtual-environment creation command; verify Python is installed and available in PowerShell.
- **No Tkinter window:** Try `py -m tkinter` on Windows or `python3 -m tkinter` in WSL. In WSL, check that GUI support (WSLg) is enabled and current.
- **`rebeca-dashboard` not found:** Invoke the virtual environment executable directly (`.\.venv\Scripts\rebeca-dashboard.exe` in PowerShell, `.venv/bin/rebeca-dashboard` in Ubuntu).
- **PowerShell refuses `.venv\Scripts\Activate.ps1`:** No activation is needed when using the explicit executable paths above.
- **`setuptools` missing:** Run `python -m pip install --upgrade pip setuptools wheel` using the virtual environment's Python and reinstall with `python -m pip install -e .`.
- **RMC compile failures:** Verify `java -version`, `g++ --version`, the JAR path, and the project's [verification guide](VERIFICATION_GUIDE.md). Do not treat compilation errors or timeouts as a `satisfied` verdict.

## Project status

Ubuntu is the tested reference platform for the research results. **Native Windows remains experimental until someone runs the tests and verifies the Tkinter dashboard on Windows.** The WSL2 route reuses the Linux toolchain, but individual Windows machines and GUI configurations still need local testing. The formal guarantees concern the bounded Timed Rebeca model, not the desktop platform or robot hardware.
