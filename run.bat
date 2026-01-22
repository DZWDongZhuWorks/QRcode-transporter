@echo off
REM Helper script to run python commands in the 'qrcode' environment
REM Usage: run.bat script.py [args...]

REM Activate Conda Environment
CALL "C:\ProgramData\anaconda3\Scripts\activate.bat" qrcode

REM Run the command
python %*
