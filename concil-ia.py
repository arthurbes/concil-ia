import pandas as pd
from google import genai
from google.genai import types
import json
import os
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
import threading
import queue
import re
from PIL import Image, ImageTk
import webbrowser

# ==========================================
# CONFIGURATIONS & GLOBAL VARIABLES
# ==========================================
CONFIG_FILE_PATH = os.path.join(os.path.expanduser("~"), ".concili_ia_config.json")
api_client = None

def load_api_key():
    """Loads the API key from the local hidden JSON file."""
    if os.path.exists(CONFIG_FILE_PATH):
        try:
            with open(CONFIG_FILE_PATH, 'r') as file:
                data = json.load(file)
                return data.get("api_key", "").strip()
        except Exception:
            return ""
    return ""

def center_window(window, width, height):
    """Centers a window on the primary monitor or relative to multiple monitors."""
    screen_width = window.winfo_screenwidth()
    screen_height = window.winfo_screenheight()
    
    # If width is very large (multi-monitor), assume primary is on the left
    if screen_width > 2500:
        actual_width = screen_width / 2
    else:
        actual_width = screen_width

    x = int(actual_width/2 - width/2)
    y = int(screen_height/2 - height/2)
    window.geometry(f'{width}x{height}+{x}+{y}')

def save_api_key(key):
    """Saves the API key to the local hidden JSON file."""
    with open(CONFIG_FILE_PATH, 'w') as file:
        json.dump({"api_key": key}, file)

def show_help():
    """Shows the required CSV format to the user."""
    help_title = "O arquivo CSV deve conter EXATAMENTE as seguintes colunas:"
    help_text = (
        "1. Data (DD/MM/YYYY)\n"
        "2. Lçto (ID do Lançamento)\n"
        "3. Histórico (Descrição da transação)\n"
        "4. C. Custo (Código do Centro de Custo)\n"
        "5. Débito (Valor em R$)\n"
        "6. Crédito (Valor em R$)\n\n"
        "As cabeçalhos devem estar na primeira linha.\n"
        "O sistema aceita valores formatados como 'R$ 1.234,56' ou '1234.56'."
    )
    messagebox.showinfo("Formato do Arquivo", help_title, detail=help_text)

def open_gemini_link():
    """Opens the Google AI Studio page to get an API key."""
    webbrowser.open("https://aistudio.google.com/api-keys")

# ==========================================
# PYTHON FAST PRE-MATCH (OBVIOUS PAIRS)
# ==========================================
def extract_invoice_number(history_text):
    """Extracts invoice numbers (NF) from the history string."""
    if not isinstance(history_text, str):
        return None
    match = re.search(r'NF\.?\s*0*(\d+)', history_text, re.IGNORECASE)
    if match:
        return match.group(1)
    return None

def find_obvious_matches(debits_list, credits_list):
    """
    Attempts to match items based on exact Value, Cost Center, and History/NF.
    Returns the found obvious pairs, remaining debits, and remaining credits.
    """
    obvious_pairs = []
    remaining_debits = []
    available_credits = credits_list.copy()

    for deb in debits_list:
        deb_invoice = extract_invoice_number(deb['Histórico'])
        deb_text = str(deb['Histórico']).strip().upper()
        deb_cost_center = str(deb['C. Custo']).strip().upper()
        deb_date = str(deb['Data']).strip()

        match_found = False

        for cred in available_credits:
            cred_invoice = extract_invoice_number(cred['Histórico'])
            cred_text = str(cred['Histórico']).strip().upper()
            cred_cost_center = str(cred['C. Custo']).strip().upper()
            cred_date = str(cred['Data']).strip()

            is_same_history = (deb_text == cred_text)
            is_same_invoice = (deb_invoice is not None and cred_invoice is not None and deb_invoice == cred_invoice)
            is_same_cost_center = (deb_cost_center == cred_cost_center)
            is_same_date = (deb_date == cred_date)

            # Rule: Must have same Cost Center AND (Same History OR Same Invoice)
            if is_same_cost_center and (is_same_history or is_same_invoice):
                reason = "Conciliação Óbvia (Mesmo C. Custo e Histórico/NF)"
                if is_same_date:
                    reason = "Conciliação Óbvia (Data, C. Custo e NF idênticos)"

                obvious_pairs.append({
                    "id_debito": deb['ID_Linha'],
                    "id_credito": cred['ID_Linha'],
                    "motivo": reason
                })
                available_credits.remove(cred)
                match_found = True
                break

        if not match_found:
            remaining_debits.append(deb)

    return obvious_pairs, remaining_debits, available_credits

# ==========================================
# ARTIFICIAL INTELLIGENCE CALL & AUTO-FALLBACK
# ==========================================
def ask_ai_for_matches(debits, credits, log_callback=None):
    """Sends remaining items to Google Gemini AI to find semantic matches."""
    global api_client
    
    prompt_instruction = f"""
    Você é um assistente contábil sênior focado em conciliação.
    Encontre os pares entre as listas de DÉBITO e CRÉDITO abaixo. 
    Considere a similaridade semântica do Histórico, proximidade da Data e C. Custo. O campo 'Lçto' é o ID do sistema.
    
    DÉBITOS (Órfãos):
    {json.dumps(debits, ensure_ascii=False, indent=2)}
    
    CRÉDITOS (Órfãos):
    {json.dumps(credits, ensure_ascii=False, indent=2)}
    
    Responda APENAS com um array JSON no formato exato abaixo, contendo os pares encontrados:
    [
      {{"id_debito": 1, "id_credito": 99, "motivo": "Similaridade no nome do fornecedor e datas próximas"}}
    ]
    Se não encontrar nenhum par seguro, retorne um array vazio [].
    """
    
    # Lista de modelos do melhor/mais rápido para o mais garantido (Fallback)
    model_name = 'gemini-2.0-flash'
    
    wait_time_seconds = 15
    
    for attempt in range(3): 
        try:
            response = api_client.models.generate_content(
                model=model_name, 
                contents=prompt_instruction,
                config=types.GenerateContentConfig(
                    response_mime_type='application/json',
                )
            )
            return json.loads(response.text)
            
        except Exception as error:
            error_msg = str(error)
            
            # Se o modelo não existe nessa conta (404), desiste desse modelo e vai pro próximo da lista
            if "404" in error_msg or "NOT_FOUND" in error_msg:
                if log_callback and attempt == 0:
                    log_callback(f"⚠️ Modelo '{model_name}' não liberado na sua chave (404). Buscando alternativa...")
                break # Sai do 'for attempt' e vai para o próximo 'model_name'
            
            # Se o erro for cota/limite de tempo (429), pausa e tenta de novo no mesmo modelo
            elif "429" in error_msg or "RESOURCE_EXHAUSTED" in error_msg:
                if attempt < 2:
                    if log_callback:
                        log_callback(f"⚠️ Limite da API no '{model_name}'. Aguardando {wait_time_seconds}s (Tentativa {attempt + 1}/3)...")
                    time.sleep(wait_time_seconds)
                    wait_time_seconds += 15 # Aumenta o tempo de espera a cada erro
                    continue 
                else:
                    break # Se falhou 3 vezes por limite, desiste desse modelo e tenta o próximo
            
            # Se for outro erro bizarro de conexão, retorna o erro
            else:
                return {"error": error_msg}

# ==========================================
# MAIN APPLICATION CLASS (GUI)
# ==========================================
class ReconciliationApp:
    def __init__(self, root_window):
        self.root = root_window
        center_window(self.root, 550, 680)
 
        logo_path = "CONCIL-IA.png"
        if os.path.exists(logo_path):
            try:
                img = Image.open(logo_path)
                base_width = 250
                w_percent = (base_width / float(img.size[0]))
                h_size = int((float(img.size[1]) * float(w_percent)))
                img = img.resize((base_width, h_size), Image.Resampling.LANCZOS)
                
                self.logo_img = ImageTk.PhotoImage(img)
                tk.Label(self.root, image=self.logo_img).pack(pady=(20, 0))
            except Exception as e:
                print(f"Erro ao carregar logo: {e}")
 
        tk.Label(self.root, text="Conciliador Contábil Inteligente", font=("Arial", 14, "bold")).pack(pady=10)
 
        button_frame = tk.Frame(self.root)
        button_frame.pack(pady=5)
 
        self.start_button = tk.Button(
            button_frame, text="▶ Iniciar Conciliação", command=self.start_processing_thread,
            width=20, bg="#4CAF50", fg="white", font=("Arial", 10, "bold"), disabledforeground="#388E3C", cursor="hand2"
        )
        self.start_button.grid(row=0, column=0, padx=5)
 
        tk.Button(
            button_frame, text="⚙️ Configurar API", command=self.configure_api, width=15, font=("Arial", 10), cursor="hand2"
        ).grid(row=0, column=1, padx=5)
 
        self.progress_bar = ttk.Progressbar(self.root, orient="horizontal", length=400, mode="determinate")
        self.progress_bar.pack(pady=10)
 
        tk.Label(self.root, text="Log de Atividades:", font=("Arial", 10)).pack(anchor="w", padx=60)
        self.log_text_area = tk.Text(self.root, height=12, width=65, font=("monospace", 9))
        self.log_text_area.pack(pady=5, padx=20)

        # Help button at the very bottom
        tk.Button(
            self.root, text="ℹ️ Ajuda (Layout do CSV)", command=show_help, width=25, font=("Arial", 9), cursor="hand2"
        ).pack(side="bottom", pady=20)

        self.root.title("CONCIL-IA")

        self.message_queue = queue.Queue()
        self.root.after(100, self.process_ui_queue)    

    def configure_api(self):
        """Custom centered dialog for API Key configuration."""
        dialog = tk.Toplevel(self.root)
        dialog.title("Configuração de API")
        center_window(dialog, 400, 250)
        dialog.transient(self.root)
        dialog.grab_set()

        tk.Label(dialog, text="Configuração de Inteligência Artificial", font=("Arial", 11, "bold")).pack(pady=10)
        tk.Label(dialog, text="Cole sua chave de API do Google Gemini abaixo:").pack(pady=5)
        
        entry = tk.Entry(dialog, width=40, show="*")
        entry.insert(0, load_api_key())
        entry.pack(pady=5, padx=20)

        btn_container = tk.Frame(dialog)
        btn_container.pack(pady=15)

        def save():
            key = entry.get().strip()
            if key:
                save_api_key(key)
                messagebox.showinfo("Sucesso", "Chave salva com sucesso!", parent=dialog)
                dialog.destroy()
            else:
                messagebox.showwarning("Aviso", "A chave não pode estar vazia.", parent=dialog)

        tk.Button(btn_container, text="Salvar", command=save, width=10, bg="#4CAF50", fg="white").grid(row=0, column=0, padx=5)
        tk.Button(btn_container, text="Cancelar", command=dialog.destroy, width=10).grid(row=0, column=1, padx=5)
        
        tk.Button(
            dialog, text="❓ Não tem uma chave? Obtenha aqui!", 
            command=open_gemini_link, fg="#1A73E8", cursor="hand2", font=("Arial", 9, "underline"), borderwidth=0
        ).pack(pady=5)

    def write_log(self, message):
        self.message_queue.put(("log", message))
        print(message)

    def update_progress_bar(self, current_value, max_value=None):
        self.message_queue.put(("progress", (current_value, max_value)))

    def process_ui_queue(self):
        try:
            while True:
                msg_type, payload = self.message_queue.get_nowait()
                if msg_type == "log":
                    self.log_text_area.insert(tk.END, f"{payload}\n")
                    self.log_text_area.see(tk.END)
                elif msg_type == "progress":
                    current_val, max_val = payload
                    if max_val:
                        self.progress_bar["maximum"] = max_val
                    self.progress_bar["value"] = current_val
                self.message_queue.task_done()
        except queue.Empty:
            pass
        self.root.after(100, self.process_ui_queue)

    def start_processing_thread(self):
        self.start_button.config(state="disabled")
        self.log_text_area.delete("1.0", tk.END)
        threading.Thread(target=self.run_reconciliation_workflow, daemon=True).start()

    def run_reconciliation_workflow(self):
        global api_client
        try:
            api_key = load_api_key()
            if not api_key:
                self.write_log("ERRO: Chave de API não configurada.")
                messagebox.showwarning("Aviso", "Configure a chave de API primeiro clicando em 'Configurar API'.")
                self.root.after(0, lambda: self.start_button.config(state="normal"))
                return

            api_client = genai.Client(api_key=api_key)

            self.write_log("Aguardando seleção de arquivo...")
            selected_file_path = filedialog.askopenfilename(
                title="Selecione o arquivo CSV do Livro Razão",
                filetypes=[("Arquivos CSV", "*.csv")]
            )

            if not selected_file_path:
                self.write_log("Operação cancelada pelo usuário.")
                self.root.after(0, lambda: self.start_button.config(state="normal"))
                return

            self.write_log(f"Lendo arquivo: {os.path.basename(selected_file_path)}")

            dataframe = pd.read_csv(selected_file_path)
            dataframe.columns = [col.strip() for col in dataframe.columns]
            dataframe = dataframe.dropna(subset=['Data']).copy()

            def parse_currency_string(value):
                if pd.isna(value) or value == '-' or value == '':
                    return 0.0
                if isinstance(value, (int, float)):
                    return float(value)
                cleaned_str = str(value).replace('R$', '').replace(' ', '').strip()
                cleaned_str = cleaned_str.replace('.', '').replace(',', '.')
                try:
                    return float(cleaned_str)
                except Exception:
                    return 0.0

            dataframe['Débito'] = dataframe['Débito'].apply(parse_currency_string)
            dataframe['Crédito'] = dataframe['Crédito'].apply(parse_currency_string)

            dataframe = dataframe.reset_index().rename(columns={'index': 'ID_Linha'})

            debits_dataframe = dataframe[dataframe['Débito'] > 0]
            credits_dataframe = dataframe[dataframe['Crédito'] > 0]

            self.write_log(f"Encontrados: {len(debits_dataframe)} Débitos e {len(credits_dataframe)} Créditos.")

            shared_monetary_values = list(set(debits_dataframe['Débito']).intersection(set(credits_dataframe['Crédito'])))
            total_iterations = len(shared_monetary_values)
            self.update_progress_bar(0, total_iterations)

            final_reconciliation_results = []
            matched_line_ids = set()

            for index, current_value in enumerate(shared_monetary_values):
                batch_debits = debits_dataframe[debits_dataframe['Débito'] == current_value]
                batch_credits = credits_dataframe[credits_dataframe['Crédito'] == current_value]

                debits_dict_list = batch_debits[['ID_Linha', 'Lçto', 'Data', 'Histórico', 'C. Custo']].to_dict('records')
                credits_dict_list = batch_credits[['ID_Linha', 'Lçto', 'Data', 'Histórico', 'C. Custo']].to_dict('records')

                matched_pairs, orphans_debits, orphans_credits = find_obvious_matches(debits_dict_list, credits_dict_list)

                if orphans_debits and orphans_credits:
                    self.write_log(f"R$ {current_value:.2f} -> {len(matched_pairs)} óbvios | {len(orphans_debits)} para IA...")

                    ai_discovered_pairs = ask_ai_for_matches(orphans_debits, orphans_credits, log_callback=self.write_log)

                    if isinstance(ai_discovered_pairs, dict) and "error" in ai_discovered_pairs:
                        self.write_log(f"Aviso da IA: {ai_discovered_pairs['error']}")
                    elif isinstance(ai_discovered_pairs, list):
                        matched_pairs.extend(ai_discovered_pairs)

                    time.sleep(5)
                else:
                    self.write_log(f"R$ {current_value:.2f} -> 100% resolvido pelo sistema local.")

                for pair in matched_pairs:
                    try:
                        debit_id, credit_id = pair['id_debito'], pair['id_credito']
                        debit_row = debits_dataframe[debits_dataframe['ID_Linha'] == debit_id].iloc[0]
                        credit_row = credits_dataframe[credits_dataframe['ID_Linha'] == credit_id].iloc[0]

                        # Save the matched IDs to easily find leftovers later
                        matched_line_ids.add(debit_id)
                        matched_line_ids.add(credit_id)

                        final_reconciliation_results.append({
                            'Valor (R$)': current_value,
                            'Lçto Débito': debit_row['Lçto'],
                            'Data Débito': debit_row['Data'],
                            'Histórico Débito': debit_row['Histórico'],
                            'C. Custo Débito': debit_row['C. Custo'],
                            'Lçto Crédito': credit_row['Lçto'],
                            'Data Crédito': credit_row['Data'],
                            'Histórico Crédito': credit_row['Histórico'],
                            'C. Custo Crédito': credit_row['C. Custo'],
                            'Motivo (Origem)': pair.get('motivo', 'Similaridade (IA)')
                        })
                    except Exception:
                        pass

                self.update_progress_bar(index + 1)

            # --- EXPORTING RESULTS ---
            output_directory = os.path.dirname(selected_file_path)

            # 1. Export Successfully Reconciled Data
            if final_reconciliation_results:
                reconciled_file_name = "Resultado_Conciliacao_Sucesso.csv"
                reconciled_file_path = os.path.join(output_directory, reconciled_file_name)

                results_df = pd.DataFrame(final_reconciliation_results)
                results_df.to_csv(reconciled_file_path, index=False, encoding='utf-8-sig')
                self.write_log(f"SUCESSO: Salvo em {reconciled_file_name}")
            else:
                self.write_log("AVISO: Nenhum par encontrado para conciliar.")

            # 2. Export Unreconciled / Leftovers Data (Pendências)
            unmatched_dataframe = dataframe[~dataframe['ID_Linha'].isin(matched_line_ids)].copy()

            if not unmatched_dataframe.empty:
                # Create a specific 'Tipo' column for better readability
                unmatched_dataframe['Tipo'] = unmatched_dataframe.apply(
                    lambda row: 'Débito' if row['Débito'] > 0 else 'Crédito', axis=1
                )

                # Consolidate 'Valor' instead of having two columns of zeros
                unmatched_dataframe['Valor (R$)'] = unmatched_dataframe.apply(
                    lambda row: row['Débito'] if row['Débito'] > 0 else row['Crédito'], axis=1
                )

                # Filter and Reorder columns
                columns_to_keep = ['Data', 'Tipo', 'Lçto', 'Histórico', 'C. Custo', 'Valor (R$)']
                unmatched_dataframe = unmatched_dataframe[columns_to_keep]

                # Sort by Type (Crédito/Débito) then by Date
                unmatched_dataframe['Data_dt'] = pd.to_datetime(unmatched_dataframe['Data'], format='%d/%m/%Y', errors='coerce')
                unmatched_dataframe = unmatched_dataframe.sort_values(by=['Tipo', 'Data_dt'])
                unmatched_dataframe = unmatched_dataframe.drop(columns=['Data_dt'])

                # Save to CSV
                pending_file_name = "Pendencias_Nao_Conciliadas.csv"
                pending_file_path = os.path.join(output_directory, pending_file_name)
                unmatched_dataframe.to_csv(pending_file_path, index=False, encoding='utf-8-sig')

                self.write_log(f"AVISO: {len(unmatched_dataframe)} pendências salvas em {pending_file_name}")

            messagebox.showinfo(
                "Processo Concluído",
                "Conciliação finalizada!",
                detail="Os arquivos 'Resultado_Conciliacao_Sucesso' e 'Pendencias_Nao_Conciliadas' foram salvos na mesma pasta do arquivo original."
            )

        except Exception as critical_error:
            self.write_log(f"ERRO CRÍTICO: {critical_error}")
            messagebox.showerror("Erro Crítico", f"Ocorreu um erro inesperado:\n{str(critical_error)}")
        finally:
            self.root.after(0, lambda: self.start_button.config(state="normal"))

# ==========================================
# APPLICATION ENTRY POINT
# ==========================================
if __name__ == "__main__":
    main_window = tk.Tk()
    app_instance = ReconciliationApp(main_window)
    main_window.mainloop()