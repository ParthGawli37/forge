@echo off
rem One command for FORGE on Windows. Run "forge" (start), or "forge help" for the rest.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\forge.ps1" %*
