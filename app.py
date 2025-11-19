import streamlit as st
import pandas as pd
from fpdf import FPDF
import io

# --- CONFIGURAÇÃO DA PÁGINA ---
st.set_page_config(page_title="Simulador Tributário Completo", layout="wide")

# --- FUNÇÕES DE CÁLCULO TRIBUTÁRIO ---

def calcular_fator_r(folha, faturamento_12m):
    if faturamento_12m == 0: return 0
    return (folha * 12) / faturamento_12m

def calc_simples_nacional(receita_mensal, faturamento_12m, fator_r, tipo_atividade):
    """
    Calcula Simples Nacional considerando Anexo I (Comércio) ou III/V (Serviços).
    """
    # Tabelas (Limites, Alíquota Nominal, Parcela a Deduzir)
    
    # Anexo I - Comércio
    tabela_anexo_i = [
        (180000, 0.04, 0),
        (360000, 0.073, 5940),
        (720000, 0.095, 13860),
        (1800000, 0.107, 22500),
        (3600000, 0.143, 87300),
        (4800000, 0.19, 378000)
    ]

    # Anexo III - Serviços (Fator R >= 28%)
    tabela_anexo_iii = [
        (180000, 0.06, 0),
        (360000, 0.112, 9360),
        (720000, 0.135, 17640),
        (1800000, 0.16, 35640),
        (3600000, 0.21, 125640),
        (4800000, 0.33, 648000)
    ]
    
    # Anexo V - Serviços (Fator R < 28%)
    tabela_anexo_v = [
        (180000, 0.155, 0),
        (360000, 0.18, 4500),
        (720000, 0.195, 9900),
        (1800000, 0.205, 17100),
        (3600000, 0.23, 62100),
        (4800000, 0.305, 540000)
    ]

    # Definição da Tabela
    nome_anexo = ""
    tabela = []

    if tipo_atividade == "Comércio":
        tabela = tabela_anexo_i
        nome_anexo = "Anexo I (Comércio)"
    else:
        # Lógica do Fator R para Serviços
        if fator_r >= 0.28:
            tabela = tabela_anexo_iii
            nome_anexo = "Anexo III (Serviços)"
        else:
            tabela = tabela_anexo_v
            nome_anexo = "Anexo V (Serviços)"

    # Encontrar faixa e calcular
    aliquota_nominal = 0
    deducao = 0
    
    for limite, aliq, ded in tabela:
        if faturamento_12m <= limite:
            aliquota_nominal = aliq
            deducao = ded
            break
    else:
        aliquota_nominal = tabela[-1][1]
        deducao = tabela[-1][2]

    if faturamento_12m > 0:
        aliquota_efetiva = ((faturamento_12m * aliquota_nominal) - deducao) / faturamento_12m
    else:
        aliquota_efetiva = tabela[0][1]

    imposto = receita_mensal * aliquota_efetiva
    return imposto, aliquota_efetiva, nome_anexo

def calc_lucro_presumido(receita_mensal, tipo_atividade, aliq_iss_icms):
    """
    PIS/COFINS Cumulativo (0.65% + 3.00%)
    IRPJ/CSLL: Base varia conforme atividade.
    ISS ou ICMS conforme input do usuário.
    """
    pis = receita_mensal * 0.0065
    cofins = receita_mensal * 0.03
    
    # Imposto Municipal/Estadual Variável
    imposto_local = receita_mensal * (aliq_iss_icms / 100)
    
    # Definição da Base de Presunção
    if tipo_atividade == "Comércio":
        base_irpj = receita_mensal * 0.08
        base_csll = receita_mensal * 0.12
    else: # Serviços
        base_irpj = receita_mensal * 0.32
        base_csll = receita_mensal * 0.32

    # IRPJ (15% + Adicional 10% sobre excedente de 20k)
    irpj = base_irpj * 0.15
    if base_irpj > 20000:
        irpj += (base_irpj - 20000) * 0.10
        
    csll = base_csll * 0.09
    
    total = pis + cofins + imposto_local + irpj + csll
    return total, (total/receita_mensal)

def calc_lucro_real(receita, custos, despesas, folha, tipo_atividade, aliq_iss_icms):
    """
    Lucro Real Não Cumulativo.
    Assume que 'Custos' geram crédito de PIS/COFINS e ICMS (se comércio).
    """
    # PIS (1.65%) e COFINS (7.60%) - Não Cumulativo
    # Crédito sobre Custos (Simplificação para MVP)
    pis_debito = receita * 0.0165
    pis_credito = custos * 0.0165
    pis_final = max(0, pis_debito - pis_credito)
    
    cofins_debito = receita * 0.076
    cofins_credito = custos * 0.076
    cofins_final = max(0, cofins_debito - cofins_credito)
    
    # ICMS ou ISS
    if tipo_atividade == "Comércio":
        # Lógica de Crédito de ICMS (Débito na venda - Crédito na compra/custo)
        icms_debito = receita * (aliq_iss_icms / 100)
        icms_credito = custos * (aliq_iss_icms / 100) # Assumindo mesma alíquota na entrada
        imposto_local = max(0, icms_debito - icms_credito)
    else:
        # ISS (Cumulativo geralmente, sem crédito na entrada padrão)
        imposto_local = receita * (aliq_iss_icms / 100)
    
    # IRPJ e CSLL sobre Lucro Líquido Real
    # Deduz tudo para achar o lucro real
    lucro_operacional = receita - custos - despesas - folha - imposto_local - pis_final - cofins_final
    
    if lucro_operacional <= 0:
        irpj = 0
        csll = 0
    else:
        irpj = lucro_operacional * 0.15
        if lucro_operacional > 20000:
            irpj += (lucro_operacional - 20000) * 0.10
        csll = lucro_operacional * 0.09
        
    total = pis_final + cofins_final + imposto_local + irpj + csll
    aliq_efetiva = total / receita if receita > 0 else 0
    return total, aliq_efetiva, lucro_operacional

# --- CLASSES DE EXPORTAÇÃO ---
class PDFReport(FPDF):
    def header(self):
        self.set_font('Arial', 'B', 15)
        self.cell(0, 10, 'Relatório de Planejamento Tributário', 0, 1, 'C')
        self.ln(5)
    def chapter_body(self, body):
        self.set_font('Arial', '', 11)
        self.multi_cell(0, 8, body)
        self.ln()

# --- INTERFACE STREAMLIT ---

st.title("📊 Simulador Tributário: Comércio & Serviços")
st.markdown("Ferramenta avançada para comparação de regimes tributários (Simples, Presumido e Real).")

st.sidebar.header("1. Configurações Iniciais")
tipo = st.sidebar.radio("Tipo de Atividade:", ["Serviços", "Comércio"])

label_imposto = "Alíquota de ISS Municipal (%)" if tipo == "Serviços" else "Alíquota de ICMS Média (%)"
val_imposto = 5.0 if tipo == "Serviços" else 18.0
aliq_local = st.sidebar.number_input(label_imposto, min_value=0.0, max_value=30.0, value=val_imposto, step=0.5)

st.sidebar.divider()
st.sidebar.header("2. Dados Financeiros")

receita = st.sidebar.number_input("Receita Mensal (R$)", min_value=0.0, value=50000.0, step=1000.0)
folha = st.sidebar.number_input("Folha de Pagamento Mensal (R$)", min_value=0.0, value=15000.0, step=500.0)

help_custos = "Custos diretos (Ex: Mercadorias para revenda ou custo do serviço). Gera crédito no Lucro Real."
custos = st.sidebar.number_input("Custos/Compras Mensais (R$)", min_value=0.0, value=20000.0, step=500.0, help=help_custos)
despesas = st.sidebar.number_input("Despesas Operacionais (R$)", min_value=0.0, value=5000.0, step=500.0)

r12_input = st.sidebar.number_input("Faturamento Últimos 12 Meses (Opcional)", min_value=0.0, value=0.0)

if st.sidebar.button("Calcular Cenários"):
    
    # Tratamento R12
    if r12_input > 0:
        r12 = r12_input
    else:
        r12 = receita * 12
        st.info(f"ℹ️ RBT12 estimado em R$ {r12:,.2f} (anualização da receita mensal).")

    # Cálculos
    fator_r = calcular_fator_r(folha, r12)
    
    tax_simples, aliq_simples, anexo_simples = calc_simples_nacional(receita, r12, fator_r, tipo)
    tax_presumido, aliq_presumido = calc_lucro_presumido(receita, tipo, aliq_local)
    tax_real, aliq_real, lucro_real_val = calc_lucro_real(receita, custos, despesas, folha, tipo, aliq_local)

    resultados = {
        "Simples Nacional": tax_simples,
        "Lucro Presumido": tax_presumido,
        "Lucro Real": tax_real
    }
    
    melhor_opcao = min(resultados, key=resultados.get)
    economia = max(resultados.values()) - min(resultados.values())

    # --- EXIBIÇÃO ---
    st.divider()
    col1, col2, col3 = st.columns(3)
    
    col1.metric("Simples Nacional", f"R$ {tax_simples:,.2f}", f"{aliq_simples*100:.2f}%")
    col2.metric("Lucro Presumido", f"R$ {tax_presumido:,.2f}", f"{aliq_presumido*100:.2f}%")
    col3.metric("Lucro Real", f"R$ {tax_real:,.2f}", f"{aliq_real*100:.2f}%")

    st.subheader(f"🏆 Melhor Opção: {melhor_opcao}")
    st.success(f"Economia estimada de R$ {economia:,.2f} por mês em relação à pior opção.")

    # Texto Dinâmico
    detalhes = f"ATIVIDADE: {tipo.upper()} | IMPOSTO LOCAL CONSIDERADO: {aliq_local}%\n\n"
    
    if tipo == "Serviços":
        detalhes += f"1. SIMPLES NACIONAL ({anexo_simples}):\n   - Fator R: {fator_r*100:.1f}%. Define se usa Anexo III (menor) ou V (maior).\n"
    else:
        detalhes += f"1. SIMPLES NACIONAL ({anexo_simples}):\n   - Tributação progressiva exclusiva para Comércio.\n"
        
    detalhes += f"\n2. LUCRO PRESUMIDO:\n   - Base de cálculo IRPJ: {'8%' if tipo == 'Comércio' else '32%'}.\n   - PIS/COFINS Cumulativo (3.65%).\n"
    
    detalhes += f"\n3. LUCRO REAL:\n   - Lucro Apurado: R$ {lucro_real_val:,.2f}.\n   - Regime Não-Cumulativo (Crédito de impostos sobre Custos).\n"
    if lucro_real_val < 0: detalhes += "   - VANTAGEM: Como há prejuízo contábil, IRPJ e CSLL são zerados."

    st.text_area("Entenda o Cálculo:", detalhes, height=220)

    # Gráfico e Exportação
    df_chart = pd.DataFrame.from_dict(resultados, orient='index', columns=['Imposto (R$)'])
    st.bar_chart(df_chart)

    # Excel e PDF (Mesma lógica de antes, atualizada)
    col_e1, col_e2 = st.columns(2)
    
    # Excel
    buffer_excel = io.BytesIO()
    with pd.ExcelWriter(buffer_excel, engine='openpyxl') as writer:
        df_chart.to_excel(writer, sheet_name='Analise')
    col_e1.download_button("📥 Baixar Planilha", buffer_excel.getvalue(), "analise.xlsx")

    # PDF
    pdf = PDFReport()
    pdf.add_page()
    pdf.chapter_body(f"Relatorio gerado para empresa de: {tipo}")
    pdf.chapter_body(f"Receita: R$ {receita:,.2f} | Folha: R$ {folha:,.2f}")
    pdf.chapter_body("-" * 30)
    pdf.chapter_body(detalhes)
    pdf_content = pdf.output(dest='S').encode('latin-1')
    col_e2.download_button("📄 Baixar PDF", pdf_content, "relatorio.pdf")