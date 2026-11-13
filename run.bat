@echo off
setlocal
rem Start Study Buddy (Windows 10/11). Double-click this file, or run "run.bat" in a terminal.
rem   First run : offers to install Python and Ollama with winget if missing, creates the
rem               virtual environment (.venv), installs requirements.txt, downloads the model,
rem               then opens the app.
rem   Later runs: skips the steps that are already done and just opens the app.
cd /d "%~dp0"

rem ---- 1. Python ----
set "PYEXE="
py -3 --version >nul 2>&1
if not errorlevel 1 set "PYEXE=py -3"
if defined PYEXE goto :havepython
python --version >nul 2>&1
if not errorlevel 1 set "PYEXE=python"
if defined PYEXE goto :havepython
echo Python 3 is not installed.
where winget >nul 2>&1 || goto :nopython
choice /m "Install Python 3.12 now with winget"
if errorlevel 2 goto :nopython
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
echo.
echo Python is installed. Close this window and run run.bat again.
pause
exit /b 0
:havepython

rem ---- 2. Virtual environment (only if it does not exist yet) ----
if exist ".venv\Scripts\python.exe" goto :havevenv
echo Creating the virtual environment in .venv ...
%PYEXE% -m venv .venv || goto :fail
:havevenv
set "PY=.venv\Scripts\python.exe"

rem ---- 3. Requirements (first run, or when requirements.txt has changed) ----
"%PY%" -c "import hashlib; print(hashlib.sha256(open('requirements.txt','rb').read()).hexdigest())" > ".venv\want.sha256" || goto :fail
set /p WANT=<".venv\want.sha256"
set "HAVE="
if exist ".venv\.requirements.sha256" set /p HAVE=<".venv\.requirements.sha256"
if "%WANT%"=="%HAVE%" goto :havereqs
echo Installing requirements ...
"%PY%" -m pip install --quiet --upgrade pip
"%PY%" -m pip install -r requirements.txt || goto :fail
copy /y ".venv\want.sha256" ".venv\.requirements.sha256" >nul
:havereqs

rem ---- 4a. Ollama installed? ----
where ollama >nul 2>&1 && goto :haveollama
echo Ollama is not installed.
where winget >nul 2>&1 || goto :noollama
choice /m "Install Ollama now with winget"
if errorlevel 2 goto :noollama
winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
echo.
echo Ollama is installed. Close this window and run run.bat again.
pause
exit /b 0
:haveollama

rem ---- 4b. Ollama running? (the Ollama app normally runs it; if not, start it) ----
set /a TRIES=0
:waitollama
curl -s http://localhost:11434/api/tags >nul 2>&1 && goto :ollamaok
if %TRIES%==0 (
    echo Starting Ollama ...
    start "Ollama" /min ollama serve
)
set /a TRIES+=1
if %TRIES% gtr 20 goto :ollamafail
timeout /t 1 /nobreak >nul
goto :waitollama
:ollamaok

rem ---- 4c. Model downloaded? (name read from the MODEL line in app.py) ----
"%PY%" -c "import re; print(re.search(r'^MODEL = .([\w.:-]+)', open('app.py').read(), re.M).group(1))" > ".venv\model.txt" || goto :fail
set /p MODEL=<".venv\model.txt"
ollama list | findstr /b /c:"%MODEL% " >nul
if not errorlevel 1 goto :havemodel
echo Downloading the model %MODEL% (about 5 GB, only the first time) ...
ollama pull %MODEL% || goto :fail
:havemodel

rem ---- 5. Launch ----
echo Starting Study Buddy. It opens in your browser; close this window (or press Ctrl+C) to stop it.
"%PY%" -m streamlit run app.py %*
exit /b 0

:nopython
echo Please install Python 3 from https://www.python.org/downloads/
echo (tick "Add python.exe to PATH" in the installer), then run run.bat again.
pause
exit /b 1

:noollama
echo Please install Ollama from https://ollama.com/download, then run run.bat again.
pause
exit /b 1

:ollamafail
echo Ollama did not start. Open the Ollama app from the Start menu and run run.bat again.
pause
exit /b 1

:fail
echo Something went wrong (see the message above).
pause
exit /b 1

