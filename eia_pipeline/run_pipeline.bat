@echo off
rem Called by Windows Task Scheduler. Runs one pipeline pass; exit code 0 = OK, 1 = failed.
cd /d "%~dp0"
py -3.14 pipeline.py >> "logs\scheduler_console.log" 2>&1
exit /b %ERRORLEVEL%
