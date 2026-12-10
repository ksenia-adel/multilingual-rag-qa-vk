#!/usr/bin/env bash
# Virumaa kolledži vestlusrobot: käivitamine Macis (esimene kord seab kõik ise üles).
# Запуск чат-бота на Mac (в первый раз сам всё установит).
#
# Kasutus / Использование (Terminal / Терминал):   bash start_mac.sh

cd "$(dirname "$0")" || exit 1

say() { printf '\n%s\n' "$*"; }

fail() {
  say "Midagi läks valesti / Что-то пошло не так. Vaata ülaltoodud veateadet / Смотри сообщение об ошибке выше."
  exit 1
}

# ---- 1. Python 3.11 or newer
is_ok_python() {
  "$1" -c 'import sys; sys.exit(0 if sys.version_info[:2] >= (3, 11) else 1)' >/dev/null 2>&1
}

pick_python() {
  local c
  for c in \
    /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.11 \
    /usr/local/bin/python3.13 /usr/local/bin/python3.12 /usr/local/bin/python3.11 \
    /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
    /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 \
    /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
    /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 \
    python3.13 python3.12 python3.11; do
    if command -v "$c" >/dev/null 2>&1 && is_ok_python "$c"; then
      command -v "$c"
      return 0
    fi
  done
  # Plain "python3" only when developer tools exist: otherwise macOS opens an installer dialog.
  if xcode-select -p >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1 && is_ok_python python3; then
    command -v python3
    return 0
  fi
  return 1
}

if [ ! -x .venv/bin/python ]; then
  PY="$(pick_python)" || {
    say "Python 3.11 või uuemat ei leitud. Paigalda see aadressilt https://www.python.org/downloads/ ja käivita see fail uuesti."
    say "Python 3.11 или новее не найден. Установи его с https://www.python.org/downloads/ и запусти этот файл ещё раз."
    exit 1
  }
  say "Kasutan Pythonit / Использую Python: $PY"
  "$PY" -m venv .venv || fail
fi

# ---- 2. libraries (first time only)
if [ ! -f .venv/deps_ok.txt ]; then
  say "Paigaldan teegid (ainult esimene kord, 5–15 minutit, vajab internetti) / Устанавливаю библиотеки (только в первый раз, 5–15 минут, нужен интернет)..."
  .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt || fail
  echo ok > .venv/deps_ok.txt
fi

# ---- 3. search model (first time only)
if [ ! -f .venv/model_ok.txt ]; then
  say "Laen alla otsingumudeli (umbes 450 MB, ainult esimene kord) / Скачиваю модель поиска (около 450 МБ, только в первый раз)..."
  .venv/bin/python setup_helper.py model || fail
  echo ok > .venv/model_ok.txt
fi

# ---- 4. OpenAI key (kept only in the file .env in this folder)
tries=0
while true; do
  if ! grep -q '^OPENAI_API_KEY=sk-' .env 2>/dev/null; then
    tries=$((tries + 1))
    if [ "$tries" -gt 3 ]; then fail; fi
    say "Kleebi siia oma OpenAI API võti ja vajuta Enter (tähemärke ei näidata)."
    say "Вставь сюда свой ключ OpenAI API и нажми Enter (символы не отображаются)."
    key=""
    read -r -s -p "OPENAI_API_KEY: " key
    echo
    key="${key//[[:space:]]/}"
    key="${key//\"/}"
    key="${key//\'/}"
    printf 'OPENAI_API_KEY=%s\n' "$key" > .env
    chmod 600 .env
    continue
  fi
  rc=0
  .venv/bin/python setup_helper.py key || rc=$?
  if [ "$rc" -eq 2 ]; then
    rm -f .env
    continue
  fi
  break
done

# ---- 5. start
say "Käivitan vestlusroboti. Brauser avaneb ise. Hoia see aken avatud, kuni vestlusrobotit kasutad; lõpetamiseks vajuta Ctrl+C."
say "Запускаю чат-бот. Браузер откроется сам. Не закрывай это окно, пока пользуешься ботом; чтобы остановить, нажми Ctrl+C."
# printf feeds an empty line to Streamlit's one-time "enter your e-mail" question (a new computer would wait for it);
# --server.address localhost keeps the chatbot reachable only from this computer.
printf '\n' | .venv/bin/python -m streamlit run app.py --server.address localhost --browser.gatherUsageStats false
