@echo off
rem Microduck Joint Health: the desktop console of the live simulation, operator view.
rem Made by tools/make_launcher.py. Log: runs\console.log
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (start "" ".venv\Scripts\pythonw.exe" -m joint_health.cli console --operator-view & exit /b)
where pythonw >nul 2>nul && (start "" pythonw -m joint_health.cli console --operator-view & exit /b)
rem no pythonw: run with python and keep the window open on an error
python -m joint_health.cli console --operator-view || pause
