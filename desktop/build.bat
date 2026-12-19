@echo off
set "DOTNET_CLI_HOME=%~dp0..\song-app-build\dotnet-home"
set "NUGET_PACKAGES=%~dp0..\song-app-build\nuget"
set "APPDATA=%~dp0..\song-app-build\appdata"
set DOTNET_CLI_TELEMETRY_OPTOUT=1
set DOTNET_NOLOGO=1
"%~dp0..\minecraft-launcher\dotnet-sdk\dotnet.exe" publish "%~dp0src\AnnualSummary\AnnualSummary.csproj" -c Release -r win-x64 --self-contained true -o "%~dp0publish-tmp"
if errorlevel 1 exit /b %errorlevel%
copy /Y "%~dp0publish-tmp\*.exe" "%~dp0" >nul
rmdir /S /Q "%~dp0publish-tmp"
for %%f in ("%~dp0*.exe") do start /wait "" "%%f" --selftest "%~dp0selftest"
echo BUILD-AND-SELFTEST-DONE
dir "%~dp0*.exe"
type "%~dp0selftest\selftest-result.txt"
