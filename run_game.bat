@echo off
rem Launch the Dizzy desktop game with the same command used manually:
rem     python runtime\run_game.py
rem All arguments are forwarded to the game, and its exit code is returned.

setlocal
cd /d "%~dp0"
python runtime\run_game.py %*
exit /b %ERRORLEVEL%
