import streamlit as st
import sqlite3
import pandas as pd
import plotly.express as px
from fpdf import FPDF
from datetime import datetime
import io

# --- CONFIGURACIÓN DE PÁGINA ---
st.set_page_config(page_title="Gestión de Finanzas Personales", layout="wide", page_icon="💰")

# --- BASE DE DATOS SQLITE ---
DB_NAME = "finanzas.db"

CATEGORIAS_GASTO_DEFAULT = [
    "Alimentación", "Hija", "Servicios Básicos", "Vehículo",
    "Salud", "Educación", "Entretenimiento", "Deudas / Créditos", "Otros"
]

CATEGORIAS_INGRESO_DEFAULT = [
    "Sueldo", "Préstamos", "Adelantos de Sueldo", "Otros Ingresos"
]

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()

    # Tabla de movimientos
    c.execute('''
              CREATE TABLE IF NOT EXISTS movimientos (
                                                         id INTEGER PRIMARY KEY AUTOINCREMENT,
                                                         mes TEXT NOT NULL,
                                                         anio INTEGER NOT NULL,
                                                         tipo TEXT NOT NULL,
                                                         categoria TEXT NOT NULL,
                                                         detalle TEXT,
                                                         cuenta TEXT NOT NULL,
                                                         banco TEXT NOT NULL,
                                                         monto REAL NOT NULL
              )
              ''')

    # Tabla de categorías personalizadas
    c.execute('''
              CREATE TABLE IF NOT EXISTS categorias (
                                                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                                                        nombre TEXT NOT NULL UNIQUE,
                                                        tipo TEXT NOT NULL
              )
              ''')

    # Poblar categorías iniciales si la tabla está vacía
    c.execute("SELECT COUNT(*) FROM categorias")
    if c.fetchone()[0] == 0:
        for cat in CATEGORIAS_GASTO_DEFAULT:
            c.execute("INSERT OR IGNORE INTO categorias (nombre, tipo) VALUES (?, ?)", (cat, "Gasto"))
        for cat in CATEGORIAS_INGRESO_DEFAULT:
            c.execute("INSERT OR IGNORE INTO categorias (nombre, tipo) VALUES (?, ?)", (cat, "Ingreso"))

    conn.commit()
    conn.close()

def obtener_categorias_por_tipo(tipo):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT nombre FROM categorias WHERE tipo = ? ORDER BY nombre ASC", (tipo,))
    categorias = [row[0] for row in c.fetchall()]
    conn.close()
    return categorias

def agregar_categoria(nombre, tipo):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    try:
        c.execute("INSERT INTO categorias (nombre, tipo) VALUES (?, ?)", (nombre.strip(), tipo))
        conn.commit()
        exito = True
    except sqlite3.IntegrityError:
        exito = False
    conn.close()
    return exito

def agregar_movimiento(mes, anio, tipo, categoria, detalle, cuenta, banco, monto):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''
              INSERT INTO movimientos (mes, anio, tipo, categoria, detalle, cuenta, banco, monto)
              VALUES (?, ?, ?, ?, ?, ?, ?, ?)
              ''', (mes, anio, tipo, categoria, detalle, cuenta, banco, monto))
    conn.commit()
    conn.close()

def obtener_datos():
    conn = sqlite3.connect(DB_NAME)
    df = pd.read_sql_query("SELECT * FROM movimientos", conn)
    conn.close()
    return df

def eliminar_movimiento(id_mov):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("DELETE FROM movimientos WHERE id = ?", (id_mov,))
    conn.commit()
    conn.close()

# --- GENERACIÓN DE INFORME PDF CON GRÁFICOS ---
class PDF(FPDF):
    def header(self):
        self.set_font("Arial", "B", 15)
        self.cell(0, 10, "Informe de Finanzas Personales", border=False, ln=True, align="C")
        self.ln(5)

    def footer(self):
        self.set_y(-15)
        self.set_font("Arial", "I", 8)
        self.cell(0, 10, f"Página {self.page_no()}", align="C")

def generar_pdf(df_filtrado, anio, mes, total_ingresos, total_gastos, saldo, fig_cat=None, fig_comp=None):
    pdf = PDF()
    pdf.add_page()
    pdf.set_font("Arial", size=11)

    # 1. Resumen numérico
    pdf.set_font("Arial", "B", 12)
    pdf.cell(0, 10, f"Resumen del Periodo: {mes} - {anio}", ln=True)
    pdf.set_font("Arial", size=11)
    pdf.cell(0, 7, f"Total Ingresos: ${total_ingresos:,.0f}", ln=True)
    pdf.cell(0, 7, f"Total Gastos: ${total_gastos:,.0f}", ln=True)
    pdf.cell(0, 7, f"Saldo Restante: ${saldo:,.0f}", ln=True)
    pdf.ln(5)

    # 2. Inserción de Gráficos (si existen)
    if fig_cat is not None or fig_comp is not None:
        pdf.set_font("Arial", "B", 12)
        pdf.cell(0, 10, "Análisis Visual", ln=True)

        y_actual = pdf.get_y()

        # Gráfico de Categorías a la izquierda
        if fig_cat is not None:
            img_cat = io.BytesIO(fig_cat.to_image(format="png", width=500, height=350, scale=2))
            pdf.image(img_cat, x=10, y=y_actual, w=92)

        # Gráfico Comparativo a la derecha
        if fig_comp is not None:
            img_comp = io.BytesIO(fig_comp.to_image(format="png", width=500, height=350, scale=2))
            pdf.image(img_comp, x=108, y=y_actual, w=92)

        # Avanzar cursor debajo de las imágenes
        pdf.set_y(y_actual + 70)

    # 3. Tabla de movimientos
    pdf.set_font("Arial", "B", 12)
    pdf.cell(0, 10, "Detalle de Movimientos", ln=True)

    pdf.set_font("Arial", "B", 9)
    col_widths = [20, 22, 30, 48, 38, 32]
    headers = ["Mes", "Tipo", "Categoría", "Detalle", "Banco/Cuenta", "Monto"]

    for i, header in enumerate(headers):
        pdf.cell(col_widths[i], 8, header, border=1, align="C")
    pdf.ln()

    pdf.set_font("Arial", size=8)
    for _, row in df_filtrado.iterrows():
        # Evitar problemas de codificación con caracteres especiales en FPDF
        detalle_limpio = str(row["detalle"]).encode('latin-1', 'replace').decode('latin-1')[:24]
        cat_limpia = str(row["categoria"]).encode('latin-1', 'replace').decode('latin-1')[:16]
        banco_limpio = f"{row['banco']} ({row['cuenta']})".encode('latin-1', 'replace').decode('latin-1')[:20]

        pdf.cell(col_widths[0], 7, str(row["mes"]), border=1)
        pdf.cell(col_widths[1], 7, str(row["tipo"]), border=1)
        pdf.cell(col_widths[2], 7, cat_limpia, border=1)
        pdf.cell(col_widths[3], 7, detalle_limpio, border=1)
        pdf.cell(col_widths[4], 7, banco_limpio, border=1)
        pdf.cell(col_widths[5], 7, f"${row['monto']:,.0f}", border=1, align="R")
        pdf.ln()

    return bytes(pdf.output())

# --- INTERFAZ DE USUARIO ---
init_db()

MESES = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"
]

CATEGORIAS_GASTO = [
    "Alimentación", "Hija", "Servicios Básicos", "Vehículo",
    "Salud", "Educación", "Entretenimiento", "Deudas / Créditos", "Otros"
]

CATEGORIAS_INGRESO = [
    "Sueldo", "Préstamos", "Adelantos de Sueldo", "Otros Ingresos"
]

# --- BARRA LATERAL: INGRESO DE DATOS Y CATEGORÍAS ---
st.sidebar.header("📝 Registrar Movimiento")

# Selector de tipo fuera del form para actualizar dinámicamente la lista de categorías
tipo = st.sidebar.radio("Tipo de Movimiento", ["Gasto", "Ingreso"], horizontal=True)
categorias_disponibles = obtener_categorias_por_tipo(tipo)

with st.sidebar.form("form_movimiento", clear_on_submit=True):
    col1, col2 = st.columns(2)
    mes = col1.selectbox("Mes", MESES, index=datetime.now().month - 1)
    anio = col2.number_input("Año", min_value=2020, max_value=2050, value=datetime.now().year, step=1)

    categoria = st.selectbox("Categoría", categorias_disponibles)
    detalle = st.text_input("Detalle / Descripción")

    col3, col4 = st.columns(2)
    banco = col3.text_input("Banco", placeholder="Ej. BancoEstado, Chile...")
    cuenta = col4.selectbox("Tipo de Cuenta", ["Cuenta Corriente", "Tarjeta de Crédito", "Transferencia Electrónica", "Ahorro"])

    monto = st.number_input("Monto ($)", min_value=0.0, step=1000.0, format="%.0f")

    submitted = st.form_submit_button("Guardar Movimiento", use_container_width=True)

    if submitted:
        if monto > 0 and banco.strip() != "":
            agregar_movimiento(mes, anio, tipo, categoria, detalle, cuenta, banco, monto)
            st.sidebar.success("Movimiento registrado correctamente.")
        else:
            st.sidebar.error("Ingresa un monto mayor a 0 y especifica el banco.")

# Sección desplegable para crear categorías personalizadas
st.sidebar.markdown("---")
with st.sidebar.expander("➕ Crear Categoría Personalizada"):
    with st.form("form_nueva_categoria", clear_on_submit=True):
        nueva_cat_nombre = st.text_input("Nombre de la categoría", placeholder="Ej. Mascotas, Gimnasio...")
        nueva_cat_tipo = st.selectbox("Asociar a", ["Gasto", "Ingreso"])
        crear_cat_btn = st.form_submit_button("Agregar Categoría", use_container_width=True)

        if crear_cat_btn:
            if nueva_cat_nombre.strip() != "":
                if agregar_categoria(nueva_cat_nombre, nueva_cat_tipo):
                    st.success(f"✅ Categoría '{nueva_cat_nombre}' agregada.")
                    st.rerun()
                else:
                    st.warning("⚠️ Esa categoría ya existe.")
            else:
                st.error("⚠️ Escribe un nombre válido.")

# --- CUERPO PRINCIPAL: DASHBOARD ---
st.title("📊 Finanzas Personales")

df = obtener_datos()

if df.empty:
    st.info("Aún no hay movimientos registrados. Usa el panel izquierdo para agregar tu primer ingreso o gasto.")
else:
    # --- FILTROS GLOBALES (3 COLUMNAS) ---
    st.subheader("🔍 Filtros de Visualización")
    f_col1, f_col2, f_col3 = st.columns(3)

    anios_disponibles = sorted(df["anio"].unique(), reverse=True)
    anio_sel = f_col1.selectbox("Seleccionar Año", anios_disponibles)
    mes_sel = f_col2.selectbox("Seleccionar Mes", ["Todos"] + MESES)

    categorias_registradas = sorted(df["categoria"].unique())
    cat_sel = f_col3.selectbox("Seleccionar Categoría", ["Todas"] + categorias_registradas)

    # 1. Filtrado por Año y Categoría (para evolución anual)
    df_anio = df[df["anio"] == anio_sel]
    if cat_sel != "Todas":
        df_anio = df_anio[df_anio["categoria"] == cat_sel]

    # 2. Filtrado adicional por Mes (para detalle mensual y tabla)
    df_mes = df_anio[df_anio["mes"] == mes_sel] if mes_sel != "Todos" else df_anio


    # --- CÁLCULOS DE KPIs ---
    ingresos_anio = df_anio[df_anio["tipo"] == "Ingreso"]["monto"].sum()
    gastos_anio = df_anio[df_anio["tipo"] == "Gasto"]["monto"].sum()
    saldo_anio = ingresos_anio - gastos_anio

    ingresos_mes = df_mes[df_mes["tipo"] == "Ingreso"]["monto"].sum()
    gastos_mes = df_mes[df_mes["tipo"] == "Gasto"]["monto"].sum()
    saldo_mes = ingresos_mes - gastos_mes

    st.markdown("---")

    # Mostrar métricas
    m1, m2, m3, m4 = st.columns(4)
    label_mes = mes_sel if mes_sel != "Todos" else "Todo el Año"
    m1.metric(f"Gastos ({label_mes})", f"${gastos_mes:,.0f}")
    m2.metric(f"Gastos Totales ({anio_sel})", f"${gastos_anio:,.0f}")
    m3.metric(f"Ingresos Totales ({anio_sel})", f"${ingresos_anio:,.0f}")
    m4.metric(f"Saldo Restante ({anio_sel})", f"${saldo_anio:,.0f}", delta=f"${saldo_mes:,.0f} en periodo")

    st.markdown("---")

    # Variables para almacenar figuras y pasarlas al PDF
    fig_cat = None
    fig_comp = None

    # --- GRÁFICOS ---
    g_col1, g_col2 = st.columns(2)

    # 1. Gráfico de Gastos por Mes
    with g_col1:
        st.subheader(f"📅 Gastos por Mes ({anio_sel})")
        df_gastos_mes = df_anio[df_anio["tipo"] == "Gasto"].groupby("mes", as_index=False)["monto"].sum()
        df_gastos_mes["mes"] = pd.Categorical(df_gastos_mes["mes"], categories=MESES, ordered=True)
        df_gastos_mes = df_gastos_mes.sort_values("mes")

        if not df_gastos_mes.empty:
            fig_mes = px.bar(
                df_gastos_mes, x="mes", y="monto", text_auto='.2s',
                labels={"mes": "Mes", "monto": "Monto ($)"},
                color_discrete_sequence=["#EF553B"]
            )
            st.plotly_chart(fig_mes, use_container_width=True)
        else:
            st.write("No hay gastos registrados en este año.")

    # 2. Gráfico de Gastos por Categoría
    with g_col2:
        st.subheader(f"🏷️ Gastos por Categoría ({label_mes})")
        df_gastos_cat = df_mes[df_mes["tipo"] == "Gasto"].groupby("categoria", as_index=False)["monto"].sum()

        if not df_gastos_cat.empty:
            fig_cat = px.pie(
                df_gastos_cat, names="categoria", values="monto", hole=0.4,
                title=f"Distribución de Gastos ({label_mes})",
                color_discrete_sequence=px.colors.qualitative.Set3
            )
            st.plotly_chart(fig_cat, use_container_width=True)
        else:
            st.write("No hay gastos registrados para este filtro.")

    # 3. Gráfico Comparativo Ingresos vs Gastos por Mes
    st.markdown("---")
    st.subheader(f"⚖️ Comparativo: Ingresos vs. Gastos por Mes ({anio_sel})")

    df_comp = df_anio.groupby(["mes", "tipo"], as_index=False)["monto"].sum()
    df_comp["mes"] = pd.Categorical(df_comp["mes"], categories=MESES, ordered=True)
    df_comp = df_comp.sort_values("mes")

    if not df_comp.empty:
        fig_comp = px.bar(
        df_comp,
        x="mes",
        y="monto",
        color="tipo",
        barmode="group",
        text_auto='.2s',
        title=f"Ingresos vs. Gastos ({anio_sel})",
        labels={"mes": "Mes", "monto": "Monto ($)", "tipo": "Tipo"},
        color_discrete_map={"Ingreso": "#00CC96", "Gasto": "#EF553B"}
    )
        fig_comp.update_layout(legend_title_text="Tipo")
        st.plotly_chart(fig_comp, use_container_width=True)
    else:
        st.write("No hay datos suficientes para comparar en este año.")

# --- TABLA DE DETALLE Y EXPORTACIÓN PDF ---
    st.markdown("---")
    t_col1, t_col2 = st.columns([3, 1])
    t_col1.subheader("📋 Detalle de Movimientos")

    # Botón de descarga PDF (incluye los gráficos)
    pdf_bytes = generar_pdf(
        df_mes, anio_sel, label_mes, ingresos_mes, gastos_mes, saldo_mes,
        fig_cat=fig_cat, fig_comp=fig_comp
    )
    t_col2.download_button(
        label="📄 Descargar Informe PDF",
        data=pdf_bytes,
        file_name=f"Informe_Finanzas_{label_mes}_{anio_sel}.pdf",
        mime="application/pdf",
        use_container_width=True
    )
    st.dataframe(df_mes.sort_values(by="id", ascending=False), use_container_width=True, hide_index=True)

    st.dataframe(df_mes.sort_values(by="id", ascending=False), use_container_width=True, hide_index=True)

    # Opción para eliminar registros erróneos
    with st.expander("🗑️ Eliminar un registro"):
        id_borrar = st.number_input("Ingresa el ID del movimiento a eliminar", min_value=1, step=1)
    if st.button("Eliminar Registro"):
        eliminar_movimiento(id_borrar)
    st.warning(f"Registro ID {id_borrar} eliminado. Recarga o interactúa para actualizar.")
    st.rerun()