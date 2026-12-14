@echo off
setlocal
pushd "%~dp0" || exit /b 1
start "" "C:\Python313\pythonw.exe" -B "%~dp0coach.pyw"
popd
