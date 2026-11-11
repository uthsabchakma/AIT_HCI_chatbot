# Setting up Study Buddy on Windows or Mac

This takes about 20 minutes, most of it waiting for the model to download. You need about 8 GB of free RAM and 6 GB of free disk space.

You type the commands below into a terminal:

- **Windows:** press Start, type **PowerShell**, open it.
- **Mac:** press Cmd+Space, type **Terminal**, open it.

---

## Step 1. Get the bot folder

Copy the whole `chatbot` folder to your computer, for example to your Downloads folder, and rename it `bot` if you like. It must contain `app.py`, `requirements.txt`, the `prompts` folder and the `.streamlit` folder.

On a Mac, `.streamlit` is hidden in Finder. Press **Cmd+Shift+.** to show hidden files and check it is there.

## Step 2. Install Python (once)

**Windows**
1. Go to https://www.python.org/downloads/ and download the latest Python 3 (3.10 or newer).
2. Run the installer. On the first screen, **tick "Add python.exe to PATH"**, then click Install Now.
3. Close and reopen PowerShell, then check: `python --version`

**Mac**
1. Go to https://www.python.org/downloads/ and download the latest Python 3 for macOS.
2. Run the installer.
3. Close and reopen Terminal, then check: `python3 --version`

## Step 3. Go into the bot folder

**Windows** (change the path if you put it somewhere else)
```
cd $HOME\Downloads\bot
```

**Mac**
```
cd ~/Downloads/bot
```

Tip: you can type `cd ` (with a space) and then drag the folder into the terminal window to paste its path.

## Step 4. Create the virtual environment (once)

**Windows**
```
python -m venv venv
```

**Mac**
```
python3 -m venv venv
```

This makes a `venv` folder inside the bot folder.

## Step 5. Turn on the virtual environment (every time)

**Windows**
```
venv\Scripts\Activate.ps1
```
If you get a red error about "running scripts is disabled", run this once and then try again:
```
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```
(type `Y` if it asks).

**Mac**
```
source venv/bin/activate
```

You will see `(venv)` at the start of the line when it is on.

## Step 6. Install the packages (once)

With `(venv)` showing:
```
pip install -r requirements.txt
```

This installs `streamlit` (the web app) and `requests` (talks to Ollama).

---

## Install Ollama and the model

### Step 7. Install Ollama (once)
Download it from https://ollama.com/download and install it like a normal app (Windows: run the .exe; Mac: open the .zip and drag Ollama to Applications). Open the Ollama app once so it is running in the background (you will see its icon in the taskbar or menu bar).

### Step 8. Download the model (once, about 5 GB)
In the terminal:
```
ollama pull llama3.1:8b
```

That is all `app.py` needs. It sends its own instructions to `llama3.1:8b`, so you do not need to build anything else.

### Step 9. (Optional) Build the two test bots
Only if you want to chat with each bot directly in the terminal, without the app:
```
ollama create advise-first -f Modelfile.advise_first
ollama create reflect-first -f Modelfile.reflect_first
ollama run reflect-first
```
Type `/bye` to leave the chat.

### Step 10. Run the app
With `(venv)` showing and Ollama running:
```
streamlit run app.py
```
Your browser opens at http://localhost:8501. The first chat can take a minute or two while the model loads.

---

## Every time after the first setup

1. Open the terminal and go to the bot folder (Step 3).
2. Turn on the venv (Step 5).
3. Make sure the Ollama app is running.
4. `streamlit run app.py`
5. To stop the app, press **Ctrl+C** in the terminal.

## If something goes wrong

- **`python` or `pip` is "not recognized" (Windows):** Python was installed without "Add to PATH". Run the installer again, choose Modify, and tick "Add Python to environment variables". Or use `py` instead of `python`.
- **`streamlit` is "not found":** the venv is not on. Do Step 5 again, until you see `(venv)`.
- **"Connection refused" or the bot does not answer:** the Ollama app is not running. Open it and reload the page.
- **The bot is very slow:** close other programs. The model needs about 8 GB of free RAM.
- **Port 8501 is busy:** run `streamlit run app.py --server.port 8502`.
