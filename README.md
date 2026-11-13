# Study Buddy

Study Buddy is a small chatbot for a research study. It helps students rethink a stressful thought. It runs **entirely on your own computer**: chat messages never leave the laptop.

There are two versions of the bot. The researcher picks which one each participant gets:

- **A, advise-first:** gives a suggestion right away.
- **B, reflect-first:** asks a few questions first, then gives the suggestion.

Both use the same AI model (Llama 3.1 8B, run locally with Ollama). Only the instructions differ.


---

## What you need

- Windows, Mac or Linux
- About **8 GB of free RAM** and **6 GB of free disk space**
- About **20 minutes** (most of it is waiting for the model to download)

You type the commands below into a **terminal**:

- **Windows:** press Start, type **PowerShell**, open it.
- **Mac:** press Cmd+Space, type **Terminal**, open it.
- **Linux:** press Ctrl+Alt+T.

---

## Installation (once)

## Quick start (if it fails, follow the steps below)

The launcher does all the installation steps below for you (Python, Ollama, the model, the virtual environment and the packages).

- **Windows:** double-click `run.bat`
- **Mac / Linux:** open a terminal in this folder and run `bash run.sh` (or `chmod +x run.sh`, then `./run.sh`)

The first run takes about 20 minutes, mostly downloading the model. After that it opens the app in a few seconds.

---git 

### Step 1. Install Python

Download Python 3.10 or newer from https://www.python.org/downloads/

- **Windows:** in the installer, **tick "Add python.exe to PATH"** on the first screen, then click Install Now.
- **Mac:** run the installer.
- **Linux:** Python is usually already installed. You may also need `sudo apt install python3-venv`.

Close and reopen the terminal, then check it worked:

```
python --version      # Windows
python3 --version     # Mac / Linux
```

### Step 2. Install Ollama (runs the AI model)

- **Windows / Mac:** download from https://ollama.com/download and install it like a normal app. Open it once so it runs in the background.
- **Linux:** run `curl -fsSL https://ollama.com/install.sh | sh`

### Step 3. Download the AI model (about 5 GB)

```
ollama pull llama3.1:8b
```

### Step 4. Get the bot

**Option A, with Git:**
```
git clone https://github.com/uthsabchakma/AIT_HCI_chatbot.git
cd AIT_HCI_chatbot
```

**Option B, without Git:** on the GitHub page, click the green **Code** button, then **Download ZIP**. Unzip it, then open a terminal in that folder:
```
cd path/to/AIT_HCI_chatbot
```

Tip: type `cd ` (with a space) and drag the folder into the terminal to paste its path.

> The repository is private. Ask the owner to add you as a collaborator first.

### Step 5. Create the virtual environment

This keeps the bot's packages separate from the rest of your computer.

```
python -m venv venv       # Windows
python3 -m venv venv      # Mac / Linux
```

### Step 6. Turn on the virtual environment

```
venv\Scripts\Activate.ps1      # Windows
source venv/bin/activate       # Mac / Linux
```

You should now see `(venv)` at the start of the line.

**Windows:** if you get a red error saying "running scripts is disabled", run this once, type `Y`, then try again:
```
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### Step 7. Install the packages

With `(venv)` showing:
```
pip install -r requirements.txt
```

Installation is done.

---

## Running the bot (every time)

1. Open a terminal and go to the bot folder (`cd ...`).
2. Turn on the virtual environment (Step 6).
3. Make sure Ollama is running.
4. Start the app:
   ```
   streamlit run app.py
   ```
5. Your browser opens at http://localhost:8501. The first reply can take a minute or two while the model loads.
6. To stop the app, press **Ctrl+C** in the terminal.

---

## Running a study session

Consent, ratings and interview questions are in the Google Forms. The app is only the setup screen and the chat.

1. The participant fills in the Google Form: their stressor (situation and negative thought) and their ratings.
2. On the app's setup screen, enter the **participant ID**, their **cell (1 to 4)** from the assignment sheet, and the **round (1 or 2)**.
3. Check the green summary line, click **Start chat**, and turn the laptop to the participant. Start your own 10-minute timer now.
4. The participant pastes their stressor as the first message and chats.
5. At 10 minutes, click **End chat (researcher)**. The app also locks the chat at 10 minutes as a backup.
6. The participant returns to the Google Form. Click **Back to setup (researcher)** for the next round.

### Which bot each cell gets

| Cell | Stressor type | Round 1 | Round 2 |
|---|---|---|---|
| 1 | Practical problem | Advise-first (A) | Reflect-first (B) |
| 2 | Practical problem | Reflect-first (B) | Advise-first (A) |
| 3 | Evaluative belief | Reflect-first (B) | Advise-first (A) |
| 4 | Evaluative belief | Advise-first (A) | Reflect-first (B) |

The participant never sees which bot they are using.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `python` or `pip` "not recognized" (Windows) | Python was installed without PATH. Re-run the installer, choose **Modify**, tick "Add Python to environment variables". Or type `py` instead of `python`. |
| `streamlit` "not found" | The virtual environment is off. Do Step 6 again until you see `(venv)`. |
| "Connection refused" / bot doesn't answer | Ollama isn't running. Open it (Linux: `ollama serve`) and reload the page. |
| Bot is very slow | Close other programs. The model needs about 8 GB of free RAM. See "Speed" below. |
| "Port 8501 is busy" | Run `streamlit run app.py --server.port 8502` |
| "Study Buddy took too long" | Send the last message again. The app logs the error and keeps going. |

### Speed

Replies can take 25 to 160 seconds on a slow laptop. Try these, in order:

1. Start Ollama from the terminal with two caches:
   - Mac / Linux: `OLLAMA_NUM_PARALLEL=2 ollama serve`
   - Windows: `$env:OLLAMA_NUM_PARALLEL=2; ollama serve`
2. In `app.py`, set `MAX_RETRIES = 0`.
3. In `app.py`, set `SAFETY_MODEL_CHECK = False` (uses the keyword list only).

Run `ollama ps` during a chat. If it says the model is mostly on CPU, replies will stay slow on that machine.

---

## For researchers: how it works

**Files**
```
app.py                     the study app
prompts/shared.txt         persona, style, safety rules (both bots)
prompts/advise_first.txt   bot A rules
prompts/reflect_first.txt  bot B rules
Modelfile.*                optional: try each bot in the terminal
make_modelfiles.py         rebuilds the Modelfiles after you edit the prompts
logs/                      one file per participant per round (created automatically, not on GitHub)
```

**What happens for each message**

1. **Safety check:** a keyword list, then a yes/no check by the model. If either one flags self-harm, the chat pauses with a crisis message.
2. **Step note:** the app tells the model which step it is on (for example "ask question 2, no advice yet").
3. **Reply check:** the app checks the reply (90-word limit, advice at the right time). If a rule is broken, it asks the model once more.
4. **Log:** everything is saved to `logs/`.

Both bots give exactly **one** suggestion per chat (a balanced thought plus a small next step), then help the student put it in their own words. Bot B asks up to three questions first (evidence, what they'd tell a friend, a next step), unless the student asks for the answer sooner.

**Try a bot in the terminal (optional)**
```
ollama create advise-first  -f Modelfile.advise_first
ollama create reflect-first -f Modelfile.reflect_first
ollama run reflect-first
```
Type `/bye` to leave. These are less strict than the app, because they skip the step notes and reply checks. If you edit the prompts, run `python make_modelfiles.py`.

**Things to check in the pilot**

- From the logs: each chat has exactly one suggestion, bot B doesn't advise before its third question (unless asked), and how many replies go over 90 words.
- The reply check is a simple text rule and can miss things. Read a sample of the logs.
- The crisis check is mostly a keyword list. The team should verify the hotline numbers and add the real AIT Counselling contact.
- Decide `MAX_RETRIES` and `SAFETY_MODEL_CHECK` after the pilot and keep them fixed for the whole study.