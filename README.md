# CONCIL-IA: Intelligent Accounting Reconciler

**CONCIL-IA** is a specialized tool designed to automate the bank reconciliation process using Artificial Intelligence. It combines conventional algorithmic matching with the semantic power of Google Gemini to find pairs of debits and credits that traditional software often misses.

<img src="CONCIL-IA.png" alt="CONCIL-IA" width="250">

## 📊 Data Requirements

The input must be a **CSV file** with the following column structure (the system is case-sensitive and ignores whitespace around headers):

| Column | Description |
| :--- | :--- |
| `Data` | Transaction date (Format: `DD/MM/YYYY`) |
| `Histórico` | Text description of the transaction (where NF numbers are extracted) |
| `C. Custo` | Cost Center code (used for strict matching) |
| `Lçto` | System transaction ID |
| `Débito` | Positive numeric value for debits (Currency format e.g., `R$ 1.250,50`) |
| `Crédito` | Positive numeric value for credits (Currency format e.g., `R$ 1.250,50`) |

> **Note:** The conciler expects one of the value columns (`Débito` or `Crédito`) to be greater than zero for each line. A sample file named `sample_layout.csv` is provided in the repository for reference.

## 🚀 Features

-   **Dual-Layer Matching**: 
    -   **Fast Match**: Instantly pairs transactions with identical invoice numbers (NF), cost centers, and values.
    -   **AI Match**: Uses Google Gemini to analyze histories and find matches based on semantic similarity and date proximity.
-   **Modern GUI**: A user-friendly interface built with Tkinter, featuring a real-time activity log and progress bar.
-   **Exportable Results**: Generates two clean CSV files:
    -   `Resultado_Conciliacao_Sucesso.csv`: All successfully matched pairs.
    -   `Pendencias_Nao_Conciliadas.csv`: Transactions that remain open for manual review.
-   **Easy Configuration**: Built-in API key management for Google Gemini.

## 🛠️ Requirements

-   **Python 3.11+**
-   **Google Gemini API Key** (Get one at [Google AI Studio](https://aistudio.google.com/api-keys))
-   **System Dependencies (Linux only)**: `python3-tk` must be installed.

## 📦 Installation

1.  Clone the repository:
    ```bash
    git clone git@github.com:arthurbes/concil-ia.git
    cd concil-ia
    ```

2.  Create and activate a virtual environment:
    ```bash
    python -m venv venv
    source venv/bin/activate  # Linux/Mac
    # OR
    .\venv\Scripts\activate  # Windows
    ```

3.  Install dependencies:
    ```bash
    pip install -r requirements.txt
    ```

## 🖥️ How to Use

1.  Run the application:
    ```bash
    python concil-ia.py
    ```
2.  Click on **"⚙️ Configurar API"** to paste your Google Gemini Key.
3.  Click on **"▶ Iniciar Conciliação"** and select your CSV file.
4.  The system will process the data and save the results in the same folder as the original file.

## 🤖 Automated Builds

This project includes a **GitHub Actions** workflow that automatically generates a Windows Executable (`.exe`) on every push to the `main` branch. You can find the latest build in the "Actions" tab of this repository.

## 📄 License

This project is for private/professional use. Please contact the author for licensing details.
