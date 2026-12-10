@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Virumaa kolledzi vestlusrobot

rem ===== 1. find Python 3.11 or newer =====
set "PY="
if exist ".venv\Scripts\python.exe" goto :have_venv
for %%V in (3.13 3.12 3.11) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  py -3 -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3, 11) else 1)" >nul 2>&1 && set "PY=py -3"
)
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3, 11) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY goto :nopython
echo Using Python: %PY%
%PY% -m venv .venv
if errorlevel 1 goto :fail
:have_venv

rem ===== 2. libraries (first time only) =====
if exist ".venv\deps_ok.txt" goto :deps_done
echo.
echo Installing libraries ^(first time only, 5-15 minutes, internet needed^) ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :fail
echo ok> ".venv\deps_ok.txt"
:deps_done

rem ===== 3. search model (first time only) =====
if exist ".venv\model_ok.txt" goto :model_done
echo.
echo Downloading the search model ^(about 450 MB, first time only^) ...
".venv\Scripts\python.exe" setup_helper.py model
if errorlevel 1 goto :fail
echo ok> ".venv\model_ok.txt"
:model_done

rem ===== 4. OpenAI key (kept only in the file .env in this folder) =====
set "TRIES=0"
:askkey
findstr /b /c:"OPENAI_API_KEY=sk-" ".env" >nul 2>&1
if not errorlevel 1 goto :checkkey
set /a TRIES+=1
if %TRIES% GTR 3 goto :fail
echo.
echo Paste your OpenAI API key and press Enter.
echo Kleebi siia oma OpenAI API voti ja vajuta Enter.
echo Vstav syuda svoj klyuch OpenAI API i nazhmi Enter.
set "KEY="
set /p "KEY=OPENAI_API_KEY: "
set "KEY=%KEY: =%"
set "KEY=%KEY:"=%"
(echo OPENAI_API_KEY=%KEY%)> ".env"
goto :askkey

:checkkey
".venv\Scripts\python.exe" setup_helper.py key
if errorlevel 3 goto :key_unchecked
if errorlevel 2 (
  del ".env" >nul 2>&1
  echo The key was not accepted. Please try again.
  goto :askkey
)
:key_unchecked

rem ===== 5. start =====
echo.
echo Starting the chatbot. A browser window opens by itself.
echo Keep THIS window open while you use the chatbot. To stop, close it or press Ctrl+C.
rem the empty line answers Streamlit's one-time "enter your e-mail" question; localhost = reachable only from this computer
echo.| ".venv\Scripts\python.exe" -m streamlit run app.py --server.address localhost --browser.gatherUsageStats false
goto :end

:nopython
echo.
echo Python 3.11 or newer was not found.
echo Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^) and run this file again.
echo Python 3.11 voi uuemat ei leitud / Python 3.11 ili novee ne najden.
goto :end

:fail
echo.
echo Something went wrong. See the error message above.

:end
echo.
pause
