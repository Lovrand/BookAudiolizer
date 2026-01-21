import os
import asyncio
import edge_tts
import shutil
import tkinter as tk
from tkinter import filedialog
from PyPDF2 import PdfReader
from fasthtml.common import *
from pathlib import Path
import time


# --- TTS & Parsing Logic ---

async def textToSpeech(textInput: str, outputFile: str, voice: str = "en-US-AndrewMultilingualNeural",
                       runAfterCreating: int = 1):
    print(f"Generating audio to: {outputFile} using voice: {voice}")
    tts = edge_tts.Communicate(textInput, voice)
    await tts.save(outputFile)

    if bool(runAfterCreating):
        if os.name == 'nt':
            os.system(f'start "" "{outputFile}"')
        elif os.name == 'posix':
            os.system(f'xdg-open "{outputFile}"')
    print("Done")


def parse(inputFile: Path):
    extension = inputFile.suffix.lower().replace(".", "")
    if extension == "txt":
        return txtParser(inputFile)
    elif extension == "pdf":
        return pdfParser(inputFile)
    return ""


def txtParser(inputFile: Path):
    with open(inputFile, 'r', encoding='utf-8') as f:
        return f.read()


def pdfParser(inputFile: Path):
    parsedText = ""
    with open(inputFile, 'rb') as f:
        pdfObject = PdfReader(f)
        for page in pdfObject.pages:
            text = page.extract_text()
            if text:
                parsedText += text
    return parsedText.replace("\n", " ")


# --- System Dialog Helper ---

def pick_folder_dialog():
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)
        folder_selected = filedialog.askdirectory()
        root.destroy()
        return folder_selected
    except Exception as e:
        print(f"Error opening dialog: {e}")
        return ""


# --- Web App Configuration ---

style = Style("""
    .htmx-indicator { display:none; }
    .htmx-request .htmx-indicator { display:inline-block; }
    .htmx-request.htmx-indicator { display:inline-block; }

    .spinner {
        width: 40px;
        height: 40px;
        border: 4px solid #f3f3f3;
        border-top: 4px solid #3498db;
        border-radius: 50%;
        animation: spin 1s linear infinite;
        margin: 10px auto;
    }
    @keyframes spin {
        0% { transform: rotate(0deg); }
        100% { transform: rotate(360deg); }
    }
""")

app, rt = fast_app(hdrs=(style,))

upload_dir = Path("uploads")
result_dir = Path("results")
resource_dir = Path("Resources")

upload_dir.mkdir(exist_ok=True)
result_dir.mkdir(exist_ok=True)
resource_dir.mkdir(exist_ok=True)

app.static_route_exts(prefix="/results", static_path=result_dir, exts=["wav"])
app.static_route_exts(prefix="/Resources", static_path=resource_dir, exts=["wav", "mp3"])


@rt
def index():
    # Definiujemy głosy
    voices = [
        ("en-US-AndrewMultilingualNeural", "Andrew (en-US male)"),
        ("en-US-AriaNeural", "Aria (en-US female)"),
        ("pl-PL-MarekNeural", "Marek (pl-PL male)"),
        ("pl-PL-ZofiaNeural", "Zofia (pl-PL female)"),
        ("fi-FI-HarriNeural", "Harri (fi-Fi male)"),
        ("fi-FI-NooraNeural", "Noora (fi-FI female)")
    ]

    # Tworzymy opcje dla elementu Select
    voice_options = [Option(name, value=code) for code, name in voices]

    return Titled("BookAudiolizer",
                  H3("Wgraj książkę i stwórz audiobook"),
                  Form(method="post", hx_post=process_upload, hx_target="#result",
                       enctype="multipart/form-data",
                       hx_indicator="#spinner-container")(

                      Label("1. Wybierz plik do konwersji:",
                            Input(type="file", name="uploaded_file", accept=".txt,.pdf", required=True)
                            ),

                      # NOWE POLE: Wybór głosu
                      Label("2. Wybierz głos lektora:",
                            Select(*voice_options, name="voice_selection")
                            ),

                      Label("3. Wybierz folder zapisu:",
                            Div(cls="grid")(
                                Input(type="text", name="custom_output_dir", id="output_dir_input",
                                      placeholder="Domyślnie: folder 'results'"),
                                Button("📂 Wybierz folder", type="button", hx_get="/open_picker",
                                       hx_target="#output_dir_input", hx_swap="outerHTML")
                            )
                            ),

                      Label("4. Nazwa pliku wyjściowego (Opcjonalnie):",
                            Input(type="text", name="custom_filename", placeholder="nazwa_audiobooka")
                            ),

                      Br(),

                      Div(id="spinner-container", cls="htmx-indicator")(
                          Div(cls="spinner"),
                          P("Trwa opracowanie... proszę czekać.", style="text-align: center;") #rwa konwersja... proszę czekać.
                      ),

                      Button("Konwertuj na Audio", type="submit", cls="primary", id="submit-btn")
                  ),
                  Div(id="result")
                  )


@rt("/open_picker")
def open_picker():
    path = pick_folder_dialog()
    return Input(type="text",
                 name="custom_output_dir",
                 id="output_dir_input",
                 value=path,
                 placeholder="Domyślnie: folder 'results'")


@rt
async def process_upload(uploaded_file: UploadFile, voice_selection: str, custom_output_dir: str, custom_filename: str):
    if not uploaded_file.filename:
        return Div("❌ Nie wybrano pliku.")

    # 1. Zapis pliku wejściowego
    file_path = upload_dir / uploaded_file.filename
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(uploaded_file.file, buffer)

    # 2. Parsowanie tekstu
    parsedText = parse(file_path)
    if not parsedText.strip():
        return Div("❌ Nie udało się wyodrębnić tekstu.")

    # 3. Ustalenie folderu wyjściowego
    if custom_output_dir and Path(custom_output_dir).exists():
        target_dir = Path(custom_output_dir)
    else:
        target_dir = result_dir

    # 4. Ustalenie nazwy pliku
    if custom_filename:
        final_name = custom_filename if custom_filename.endswith(".wav") else f"{custom_filename}.wav"
    else:
        final_name = file_path.stem + ".wav"

    output_path = target_dir / final_name

    # 5. Konwersja z wybranym głosem
    await textToSpeech(parsedText, str(output_path), voice=voice_selection, runAfterCreating=0)

    # --- SUCCESS RESPONSE WITH CACHE BUSTER ---

    # Tworzymy unikalny parametr czasowy, np. ?t=1705123456
    timestamp = int(time.time())
    audio_url = f"/results/{final_name}?t={timestamp}"

    return Div(
        Audio(src="/Resources/LoadFinished.wav", autoplay=True, style="display:none"),
        H3("✅ Konwersja zakończona!"),
        P(f"Zapisano w: {output_path}"),

        # Dodajemy audio_url z parametrem 't', co wymusza odświeżenie w przeglądarce
        Audio(src=audio_url, controls=True) if target_dir == result_dir
        else P("Plik zapisany w folderze zewnętrznym (poza zasięgiem odtwarzacza www).")
    )


if __name__ == "__main__":
    print("Uruchamianie aplikacji na http://localhost:5001 ...")
    serve()