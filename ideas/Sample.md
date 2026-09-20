Krok po kroku: Architektura i wdrożenie systemu w Pythonie

Działanie pełnego potoku danych (pipeline) BCI obejmuje cztery główne etapy:

```
[ Opaska Muse S Athena ]
           │ (Bluetooth BLE / BLED112) [7, 15]
           ▼
[ Krok 1: Odbiór danych (BrainFlow) ] [5, 16, 18]
           │ (Surowy sygnał EEG 220 Hz + fNIRS) [4, 5]
           ▼
[ Krok 2: Filtracja sygnału (Bandpass + Notch) ] [5]
           │ (Sygnał pozbawiony szumów i zakłóceń 50Hz) [5]
           ▼
[ Krok 3: Analiza widmowa (FFT) & Ekstrakcja Cech ] [5]
           │ (Przeliczenie pasm Alfa, Beta, Theta i fNIRS) [4, 12]
           ▼
[ Krok 4: Integracja z Pętlą Gry (Pygame / UDP / LSL) ] [5]
```

Krok 1: Pobranie surowego sygnału (Data Acquisition)

- Opaska połączona jest z komputerem poprzez protokół Bluetooth BLE (zaleca się użycie adaptera BLED112 dla zapewnienia niższej latencji).
- W skrypcie Python inicjalizowany jest moduł `BoardShim` z biblioteki BrainFlow z odpowiednim identyfikatorem płytki Muse516.
- Urządzenie rozpoczyna próbkowanie surowego sygnału elektrycznego EEG z częstotliwością 220 Hz na 4–7 kanałach oraz pobiera strumień danych fNIRS4more_horiz.

Krok 2: Czyszczenie i filtracja cyfrowa sygnału (Preprocessing & Filtering)

Surowy sygnał EEG zawiera szumy sieci elektrycznej oraz artefakty mięśniowe. Należy go poddać obróbce:

1. **Filtr pasmowoprzepustowy (Bandpass Filter):** Przepuszczenie częstotliwości w zakresie od 1 Hz do 45 Hz (usunięcie wolnych dryfów linii bazowej oraz szumów wysokoczęstotliwościowych) za pomocą funkcji `DataFilter.perform_bandpass` z BrainFlow lub biblioteki `scipy.signal`.
2. **Filtr pasmowozaporowy (Notch Filter):** Wycięcie zakłóceń sieci elektrycznej o częstotliwości 50 Hz (w Europie) lub 60 Hz.
3. **Usuwanie artefaktów:** Odrzucenie lub wygładzenie okien czasowych, w których amplituda napięcia gwałtownie rośnie z powodu mrugania oczami czy napinania mięśni twarzy4. Dane z akcelerometru pozwalają zignorować próbki z ruchami głowy.

Krok 3: Analiza i ekstrakcja cech (Feature Extraction)

- Sygnał przetwarzany jest w przesuwających się oknach czasowych (np. okno 2-sekundowe przeliczane co 100 ms).
- Stosowana jest **Szybka Transformata Fouriera (FFT)** w celu przeliczenia gęstości widmowej mocy (PSD – _Power Spectral Density_).
- Wyodrębniane są kluczowe pasma częstotliwości:
    - **Theta (4–8 Hz):** Związane z obciążeniem poznawczym lub sennością.
    - **Alfa (8–12 Hz):** Odpowiadające za stan relaksacji, spokoju i wyciszenia.
    - **Beta (13–30 Hz):** Skorelowane z aktywnym skupieniem uwagi i koncentracją.
- **Wyliczenie wskaźników grywalności:**
    - **Wskaźnik Skupienia (****Focus Score****):** Przeliczany jako stosunek mocy pasma Beta do fal Theta/Alfa (np. $\frac{\text{Beta}}{\text{Theta} + \text{Alfa}}$) lub za pomocą wbudowanych w BrainFlow modeli uczenia maszynowego (`MLModel`)4more_horiz.
    - **Wskaźnik Relaksu (****Calm Score****):** Mierzony na podstawie względnej mocy pasma Alfa.
    - **Wskaźnik Wysiłku Poznawczego (fNIRS):** Mierzony jako poziom natlenienia krwi kory przedczołowej, stanowiący stabilny wskaźnik długotrwałej koncentracji.

Krok 4: Integracja z pętlą gry (Game Loop Integration)

- **Wielowątkowość:** Aby uniknąć spadków płynności gry (FPS), pobieranie i filtracja sygnału EEG odbywają się w osobnym wątku (`threading` lub `multiprocessing`).
- Przetworzone wskaźniki (znormalizowane do zakresu `0.0 – 1.0`) są przesyłane do głównej pętli gry (np. przez lokalne gniazdo UDP lub protokół LSL).
- Pętla gry modyfikuje zmienne w kodzie w oparciu o stan gracza:

```
# Przykładowa pętla logiczna w Pygame / Python
if focus_score > 0.7:
    player.mana += 2.0  # Szybka regeneracja magii [3]
    spell_damage_multiplier = 2.0  # Podwójne obrażenia [3, 8]
elif focus_score < 0.3:
    player.mana = 0
    spell_damage_multiplier = 0.2  # Osłabienie czaru [3]
```

---

Przykładowy szkielet kodu w Pythonie (BrainFlow + Pygame)

Poniższy skrypt ilustruje prostą strukturę aplikacji pobierającej dane z opaski, przeliczającej poziom skupienia i modyfikującej promień kuli energii w Pygame:

```
import time
import threading
import numpy as np
import pygame
from brainflow.board_shim import BoardShim, BrainFlowInputParams, BoardIds
from brainflow.data_filter import DataFilter, FilterTypes, DetrendOperations

# 1. Inicjalizacja BrainFlow dla opaski Muse S
params = BrainFlowInputParams()
# Domyślny port / MAC adres jeśli wymagany przez BLE
board_id = BoardIds.MUSE_S_BOARD.value
board = BoardShim(board_id, params)

board.prepare_session()
board.start_stream()

focus_level = 0.5  # Zmienna globalna wskaźnika skupienia
running = True

def eeg_processing_thread():
    global focus_level, running
    eeg_channels = BoardShim.get_eeg_channels(board_id)
    sampling_rate = BoardShim.get_sampling_rate(board_id)
    
    while running:
        time.sleep(0.1) # Odczyt co 100 ms
        data = board.get_current_board_data(256) # Pobranie ostatnich próbek
        if data.shape[21] < 128:
            continue
            
        # 2. Filtracja cyfrowa (Bandpass 1-45Hz + Notch 50Hz) [5]
        for channel in eeg_channels:
            DataFilter.detrend(data[channel], DetrendOperations.CONSTANT.value)
            DataFilter.perform_bandpass(data[channel], sampling_rate, 1.0, 45.0, 2, FilterTypes.BUTTERWORTH.value, 0)
            DataFilter.perform_notch(data[channel], sampling_rate, 50.0, 2, FilterTypes.BUTTERWORTH.value, 0)
            
        # 3. Wyliczenie mocy pasm FFT [5]
        # Pobranie wyliczonych pasm (Theta: 4-8Hz, Alpha: 8-12Hz, Beta: 13-30Hz) [4]
        band_powers = DataFilter.get_custom_band_powers(data, eeg_channels, sampling_rate, True)
        theta = np.mean(band_powers)
        alpha = np.mean(band_powers[21])
        beta = np.mean(band_powers[22])
        
        # Obliczenie uproszczonego wskaźnika skupienia Beta / (Alpha + Theta) [4, 19, 20]
        raw_focus = beta / (alpha + theta + 1e-6)
        focus_level = np.clip(raw_focus / 2.0, 0.0, 1.0) # Normalizacja 0.0 - 1.0

# Uruchomienie przetwarzania EEG w tle
thread = threading.Thread(target=eeg_processing_thread)
thread.start()

# 4. Prosta pętla gry w Pygame
pygame.init()
screen = pygame.display.set_mode((600, 600))
clock = pygame.time.Clock()

while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
            
    screen.fill((20, 20, 30))
    
    # Skalowanie promienia kuli magii na podstawie poziomu skupienia [3, 8]
    radius = int(30 + focus_level * 120)
    color = (int(255 * focus_level), 100, int(255 * (1 - focus_level)))
    
    pygame.draw.circle(screen, color, (300, 300), radius)
    pygame.display.flip()
    clock.tick(60)

# Sprzątanie zasobów
board.stop_stream()
board.release_session()
pygame.quit()
```


Sprawdź najnowsze uzycie BrainFlow na:
https://github.com/brainflow-dev/brainflow/
https://brainflow.org/2026-05-08-muse-anthena/