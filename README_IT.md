# Simulatore di diversificazione del portafoglio

Disponibile anche in [English](README.md).

Applicazione Streamlit per simulare portafogli orientati agli obiettivi tramite
Monte Carlo. Permette di costruire l'allocazione, confrontare strategie, ottimizzare
i pesi e pianificare obiettivi, rendite e spese.

## Avvio su Windows

Per creare automaticamente il virtual environment e installare le dipendenze:

```bat
run.bat
```

In alternativa:

```bat
"Windows venv setup.bat"
.venv\Scripts\activate
streamlit run app_portafoglio.py
```

Il server può essere avviato anche in modalità headless:

```bat
.venv\Scripts\python.exe -m streamlit run app_portafoglio.py --server.headless true --server.address 127.0.0.1 --server.port 8501
```

La cartella `.venv` viene creata localmente e non va distribuita.

## Dipendenze

Le dipendenze Python sono elencate in `requirements.txt`:

```text
streamlit
numpy
pandas
```

## Avvertenza

I risultati sono simulazioni basate su ipotesi modificabili e non costituiscono
previsioni di mercato o consulenza finanziaria.

## Licenza

Questo progetto è distribuito con una licenza
[GNU Affero General Public License v3 (AGPLv3)](https://www.gnu.org/licenses/agpl-3.0.html).

È possibile usare, modificare e distribuire il codice, anche per scopi commerciali,
nel rispetto dei termini AGPLv3. Le versioni modificate rese disponibili tramite
un servizio di rete devono mettere a disposizione anche il relativo codice sorgente.
