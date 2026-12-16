import streamlit as st
import pandas as pd
import plotly.express as px
from fpdf import FPDF
from datetime import datetime
from supabase import create_client, Client
import hashlib
import io

# --- CONFIGURACIÓN DE PÁGINA ---
st.set_page_config(page_title="Gestión de Finanzas Personales", layout="wide", page_icon="💰")

# --- CONEXIÓN A SUPABASE ---
@st.cache_resource
def init_supabase() -> Client:
    url = st.secrets["SUPABASE_URL"]
    key = st.secrets["SUPABASE_KEY"]
    return create_client(url, key)

supabase = init_supabase()

# --- UTILIDADES DE SEGURIDAD Y USUARIOS ---
def hashear_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

CATEGORIAS_GASTO_DEFAULT = [
    "Alimentación", "Hija", "Servicios Básicos", "Transporte",
    "Salud", "Educación", "Entretenimiento", "Deudas / Créditos", "Otros"
]

CATEGORIAS_INGRESO_DEFAULT = [
    "Sueldo", "Adelanto de Sueldo", "Ayuda Económica", "Otros Ingresos"
]

TIPOS_CUENTA = ["Cuenta Corriente", "Tarjeta de Crédito", "Cuenta Vista", "Ahorro"]

def registrar_usuario(nombre, apellido, email, password):
    email_limpio = email.strip().lower()
    # Verificar si ya existe
    existe = supabase.table("usuarios").select("id").eq("email", email_limpio).execute()
    if existe.data:
        return False, "Este correo electrónico ya está registrado."

    nuevo_usuario = {
        "nombre": nombre.strip().title(),
        "apellido": apellido.strip().title(),
        "email": email_limpio,
        "password_hash": hashear_password(password)
    }
    res = supabase.table("usuarios").insert(nuevo_usuario).execute()

    if res.data:
        user = res.data[0]
        user_id = user['id']
        # Cargar categorías por defecto para el nuevo usuario
        cats_iniciales = [{"user_id": user_id, "nombre": c, "tipo": "Gasto"} for c in CATEGORIAS_GASTO_DEFAULT] + \
                         [{"user_id": user_id, "nombre": c, "tipo": "Ingreso"} for c in CATEGORIAS_INGRESO_DEFAULT]
        supabase.table("categorias").insert(cats_iniciales).execute()
        return True, "Cuenta creada exitosamente. Ahora puedes iniciar sesión."

    else:
        return False, "Error al crear la cuenta."

def iniciar_sesion(email, password):
    email_limpio = email.strip().lower()
    res = supabase.table("usuarios").select("*").eq("email", email_limpio).eq("password_hash", hashear_password(password)).execute()
    if res.data:
        return res.data[0]
    return None

# --- PANTALLA DE LOGIN Y REGISTRO ---
def mostrar_autenticacion():
    if "usuario" not in st.session_state:
        st.session_state["usuario"] = None

    if st.session_state["usuario"] is None:
        st.title("💰 Gestión de Finanzas Personales")
        st.write("Inicia sesión o crea una cuenta gratuita para administrar tus finanzas.")

        tab_login, tab_registro = st.tabs(["🔑 Iniciar Sesión", "📝 Crear Cuenta"])

        with tab_login:
            with st.form("form_login"):
                email_in = st.text_input("Correo electrónico")
                pass_in = st.text_input("Contraseña", type="password")
                btn_login = st.form_submit_button("Ingresar", use_container_width=True)

                if btn_login:
                    user = iniciar_sesion(email_in, pass_in)
                    if user:
                        st.session_state["usuario"] = user
                        st.rerun()
                    else:
                        st.error("❌ Correo o contraseña incorrectos.")

        with tab_registro:
            with st.form("form_registro"):
                col1, col2 = st.columns(2)
                nombre_reg = col1.text_input("Nombre")
                apellido_reg = col2.text_input("Apellido")
                email_reg = st.text_input("Correo electrónico")
                pass_reg = st.text_input("Contraseña", type="password")
                btn_reg = st.form_submit_button("Registrarme", use_container_width=True)

                if btn_reg:
                    if nombre_reg.strip() and apellido_reg.strip() and email_reg.strip() and len(pass_reg) >= 4:
                        exito, mensaje = registrar_usuario(nombre_reg, apellido_reg, email_reg, pass_reg)
                        if exito:
                            st.success(f"✅ {mensaje}")
                        else:
                            st.error(f"⚠️ {mensaje}")
                    else:
                        st.warning("⚠️ Completa todos los campos (contraseña mínimo 4 caracteres).")
        st.stop()

mostrar_autenticacion()

# Datos del usuario autenticado
usuario_actual = st.session_state["usuario"]
USER_ID = usuario_actual["id"]

# --- FUNCIONES DE BASE DE DATOS POR USUARIO ---
def obtener_categorias_por_tipo(tipo):
    res = supabase.table("categorias").select("nombre").eq("user_id", USER_ID).eq("tipo", tipo).order("nombre").execute()
    return [row["nombre"] for row in res.data]

def agregar_categoria(nombre, tipo):
    try:
        supabase.table("categorias").insert({"user_id": USER_ID, "nombre": nombre.strip(), "tipo": tipo}).execute()
        return True
    except Exception:
        return False

def agregar_movimiento(mes, anio, tipo, categoria, detalle, cuenta, banco, monto):
    data = {
        "user_id": USER_ID,
        "mes": mes,
        "anio": int(anio),
        "tipo": tipo,
        "categoria": categoria,
        "detalle": detalle,
        "cuenta": cuenta,
        "banco": banco.strip(),
        "monto": float(monto)
    }
    supabase.table("movimientos").insert(data).execute()

def obtener_datos():
    res = supabase.table("movimientos").select("*").eq("user_id", USER_ID).execute()
    return pd.DataFrame(res.data)

def actualizar_movimiento(id_mov, mes, anio, tipo, categoria, detalle, cuenta, banco, monto):
    data = {
        "mes": mes,
        "anio": int(anio),
        "tipo": tipo,
        "categoria": categoria,
        "detalle": detalle,
        "cuenta": cuenta,
        "banco": banco.strip(),
        "monto": float(monto)
    }
    supabase.table("movimientos").update(data).eq("id", int(id_mov)).eq("user_id", USER_ID).execute()


def eliminar_movimiento(id_mov):
    supabase.table("movimientos").delete().eq("id", int(id_mov)).eq("user_id", USER_ID).execute()

# --- EXPORTACIÓN EXCEL Y PDF ---
def generar_excel(df_filtrado):
    output = io.BytesIO()
    df_export = df_filtrado.drop(columns=["user_id"], errors="ignore")
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_export.to_excel(writer, index=False, sheet_name="Movimientos")
    return output.getvalue()

class PDF(FPDF):
    def header(self):
        self.set_font("Arial", "B", 15)
        self.cell(0, 10, "Informe de Finanzas Personales", border=False, ln=True, align="C")
        self.ln(5)

    def footer(self):
        self.set_y(-15)
        self.set_font("Arial", "I", 8)
        self.cell(0, 10, f"Página {self.page_no()}", align="C")

def generar_pdf(df_filtrado, nombre_usuario, anio, mes, categoria, banco, total_ingresos, total_gastos, saldo, fig_cat=None, fig_comp=None):
    pdf = PDF()
    pdf.add_page()
    pdf.set_font("Arial", size=11)

    # 1. Resumen numérico
    pdf.set_font("Arial", "B", 12)
    user_limpio = nombre_usuario.encode('latin-1', 'replace').decode('latin-1')
    cat_texto = categoria.encode('latin-1', 'replace').decode('latin-1')
    banco_texto = banco.encode('latin-1', 'replace').decode('latin-1')

    pdf.cell(0, 8, f"Titular: {user_limpio}", ln=True)
    pdf.cell(0, 8, f"Periodo: {mes} - {anio} | Categoría: {cat_texto} | Banco: {banco_texto}", ln=True)
    pdf.ln(2)

    pdf.set_font("Arial", size=11)
    pdf.cell(0, 7, f"Total Ingresos: ${total_ingresos:,.0f}", ln=True)
    pdf.cell(0, 7, f"Total Gastos: ${total_gastos:,.0f}", ln=True)
    pdf.cell(0, 7, f"Saldo Restante: ${saldo:,.0f}", ln=True)
    pdf.ln(5)

    # 2. Inserción de Gráficos
    if fig_cat is not None or fig_comp is not None:
        pdf.set_font("Arial", "B", 12)
        pdf.cell(0, 10, "Análisis Visual", ln=True)

        y_actual = pdf.get_y()
        if fig_cat is not None:
            img_cat = io.BytesIO(fig_cat.to_image(format="png", width=500, height=350, scale=2))
            pdf.image(img_cat, x=10, y=y_actual, w=92)

        if fig_comp is not None:
            img_comp = io.BytesIO(fig_comp.to_image(format="png", width=500, height=350, scale=2))
            pdf.image(img_comp, x=108, y=y_actual, w=92)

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

# --- BARRA LATERAL ---
MESES = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"
]

st.sidebar.write(f"👤 **{usuario_actual['nombre']} {usuario_actual['apellido']}**")
if st.sidebar.button("🚪 Cerrar Sesión", use_container_width=True):
    st.session_state["usuario"] = None
    st.rerun()

st.sidebar.markdown("---")
st.sidebar.header("📝 Registrar Movimiento")

tipo = st.sidebar.radio("Tipo de Movimiento", ["Gasto", "Ingreso"], horizontal=True)
categorias_disponibles = obtener_categorias_por_tipo(tipo)

with st.sidebar.form("form_movimiento", clear_on_submit=True):
    col1, col2 = st.columns(2)
    mes = col1.selectbox("Mes", MESES, index=datetime.now().month - 1)
    anio = col2.number_input("Año", min_value=2020, max_value=2050, value=datetime.now().year, step=1)
    categoria = st.selectbox("Categoría", categorias_disponibles)
    detalle = st.text_input("Detalle / Descripción")
    col3, col4 = st.columns(2)
    banco = col3.selectbox("Banco", ["Banco Itaú", "Banco Bci"])
    cuenta = col4.selectbox("Tipo de Cuenta", ["Cuenta Corriente", "Tarjeta de Crédito", "Cuenta Vista", "Ahorro"])
    monto = st.number_input("Monto ($)", min_value=0.0, step=1000.0, format="%.0f")
    submitted = st.form_submit_button("Guardar Movimiento", use_container_width=True)
    if submitted:
        if monto > 0 and banco.strip() != "":
            agregar_movimiento(mes, anio, tipo, categoria, detalle, cuenta, banco, monto)
            st.sidebar.success("✅ Movimiento guardado.")
            st.rerun()
        else:
            st.sidebar.error("⚠️ Ingresa un monto mayor a 0 y especifica el banco.")


#Crear categorías personalizadas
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


#--- CUERPO PRINCIPAL: DASHBOARD ---

st.title(f"👋 ¡Hola, {usuario_actual['nombre']}!")
df = obtener_datos()
if df.empty:
    st.info("Aún no tienes movimientos registrados. Usa el panel izquierdo para agregar tu primer ingreso o gasto.")
else:
    # --- FILTROS GLOBALES (4 COLUMNAS: Año, Mes, Categoría, Banco) ---
    st.subheader("🔍 Filtros de Visualización")
    f_col1, f_col2, f_col3, f_col4 = st.columns(4)
    anios_disponibles = sorted(df["anio"].unique(), reverse=True)
    anio_sel = f_col1.selectbox("Año", anios_disponibles)
    mes_sel = f_col2.selectbox("Mes", ["Todos"] + MESES)
    categorias_registradas = sorted(df["categoria"].unique())
    cat_sel = f_col3.selectbox("Categoría", ["Todas"] + categorias_registradas)
    bancos_registrados = sorted(df["banco"].unique())
    banco_sel = f_col4.selectbox("Banco", ["Todos"] + bancos_registrados)
    # Aplicar filtros en cascada
    df_anio = df[df["anio"] == anio_sel]
    if cat_sel != "Todas":
        df_anio = df_anio[df_anio["categoria"] == cat_sel]
    if banco_sel != "Todos":
        df_anio = df_anio[df_anio["banco"] == banco_sel]
    df_mes = df_anio[df_anio["mes"] == mes_sel] if mes_sel != "Todos" else df_anio

    # --- CÁLCULOS DE KPIs ---
    ingresos_anio = df_anio[df_anio["tipo"] == "Ingreso"]["monto"].sum()
    gastos_anio = df_anio[df_anio["tipo"] == "Gasto"]["monto"].sum()
    saldo_anio = ingresos_anio - gastos_anio
    ingresos_mes = df_mes[df_mes["tipo"] == "Ingreso"]["monto"].sum()
    gastos_mes = df_mes[df_mes["tipo"] == "Gasto"]["monto"].sum()
    saldo_mes = ingresos_mes - gastos_mes
    st.markdown("---")
    m1, m2, m3, m4 = st.columns(4)
    label_mes = mes_sel if mes_sel != "Todos" else "Todo el Año"
    m1.metric(f"Gastos ({label_mes})", f"${gastos_mes:,.0f}")
    m2.metric(f"Gastos Totales ({anio_sel})", f"${gastos_anio:,.0f}")
    m3.metric(f"Ingresos Totales ({anio_sel})", f"${ingresos_anio:,.0f}")
    m4.metric(f"Saldo Restante ({anio_sel})", f"${saldo_anio:,.0f}", delta=f"${saldo_mes:,.0f} en periodo")
    st.markdown("---")
    fig_cat = None
    fig_comp = None

# --- GRÁFICOS ---
g_col1, g_col2 = st.columns(2)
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
        st.write("No hay gastos registrados para esta selección.")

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

    # --- TABLA DE DETALLE Y EXPORTACIÓN (PDF Y EXCEL) ---
    st.markdown("---")
    t_col1, t_col2, t_col3 = st.columns([2.5, 1, 1])
    t_col1.subheader("📋 Detalle de Movimientos")
    nombre_completo = f"{usuario_actual['nombre']} {usuario_actual['apellido']}"
    nombre_archivo_base = f"Finanzas_{label_mes}{anio_sel}".replace(" ", "")
    excel_bytes = generar_excel(df_mes.sort_values(by="id", ascending=False))
    t_col2.download_button(
        label="📊 Exportar Excel",
        data=excel_bytes,
        file_name=f"{nombre_archivo_base}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True
    )
    pdf_bytes = generar_pdf(
        df_mes, nombre_completo, anio_sel, label_mes, cat_sel, banco_sel,
        ingresos_mes, gastos_mes, saldo_mes,
        fig_cat=fig_cat, fig_comp=fig_comp
    )
    t_col3.download_button(
        label="📄 Descargar PDF",
        data=pdf_bytes,
        file_name=f"{nombre_archivo_base}.pdf",
        mime="application/pdf",
        use_container_width=True
    )
    df_vista = df_mes.drop(columns=["user_id"], errors="ignore").sort_values(by="id", ascending=False)
    st.dataframe(df_vista, use_container_width=True, hide_index=True)

# --- GESTIÓN DE REGISTROS: EDITAR Y ELIMINAR ---
st.markdown("---")
g_edit, g_del = st.columns(2)

# 1. Editar registro existente
with g_edit.expander("✏️ Editar un registro"):
    if not df_vista.empty:
        opciones_editar = {
            row["id"]: f"ID {row['id']} | {row['mes']} {row['anio']} - {row['categoria']} (${row['monto']:,.0f})"
            for _, row in df_vista.iterrows()
        }
    id_editar = st.selectbox(
        "Selecciona el movimiento a editar",
        options=list(opciones_editar.keys()),
        format_func=lambda x: opciones_editar[x]
    )
    mov_actual = df_vista[df_vista["id"] == id_editar].iloc[0]
    edit_tipo = st.radio(
        "Tipo", ["Gasto", "Ingreso"],
        index=0 if mov_actual["tipo"] == "Gasto" else 1,
        horizontal=True,
        key="edit_tipo_radio"
    )
    cats_edit = obtener_categorias_por_tipo(edit_tipo)
    idx_cat = cats_edit.index(mov_actual["categoria"]) if mov_actual["categoria"] in cats_edit else 0

with st.form("form_editar_movimiento"):
    e_col1, e_col2 = st.columns(2)
    idx_mes = MESES.index(mov_actual["mes"]) if mov_actual["mes"] in MESES else 0
    edit_mes = e_col1.selectbox("Mes", MESES, index=idx_mes)
    edit_anio = e_col2.number_input("Año", min_value=2020, max_value=2050, value=int(mov_actual["anio"]), step=1)
    edit_cat = st.selectbox("Categoría", cats_edit, index=idx_cat)
    edit_detalle = st.text_input("Detalle", value=str(mov_actual["detalle"] or ""))
    e_col3, e_col4 = st.columns(2)
    edit_banco = e_col3.text_input("Banco", value=str(mov_actual["banco"]))
    idx_cuenta = TIPOS_CUENTA.index(mov_actual["cuenta"]) if mov_actual["cuenta"] in TIPOS_CUENTA else 0
    edit_cuenta = e_col4.selectbox("Tipo de Cuenta", TIPOS_CUENTA, index=idx_cuenta)
    edit_monto = st.number_input("Monto ($)", min_value=0.0, value=float(mov_actual["monto"]), step=1000.0, format="%.0f")
    btn_actualizar = st.form_submit_button("💾 Guardar Cambios", use_container_width=True)

    if btn_actualizar:
        if edit_monto > 0 and edit_banco.strip() != "":
            actualizar_movimiento(
                id_editar, edit_mes, edit_anio, edit_tipo,
                edit_cat, edit_detalle, edit_cuenta, edit_banco, edit_monto
            )
            st.success(f"✅ Registro ID {id_editar} actualizado.")
            st.rerun()
        else:
            st.error("⚠️ El monto debe ser mayor a 0 y el banco no puede quedar vacío.")
    else:
        st.info("No hay movimientos visibles en este filtro para editar.")

# 2. Eliminar registro existente
with g_del.expander("🗑️ Eliminar un registro"):
    if not df_vista.empty:
        opciones_borrar = {
            row["id"]: f"ID {row['id']} | {row['mes']} {row['anio']} - {row['categoria']} (${row['monto']:,.0f})"
            for _, row in df_vista.iterrows()
        }
    id_borrar = st.selectbox(
        "Selecciona el movimiento a eliminar",
        options=list(opciones_borrar.keys()),
        format_func=lambda x: opciones_borrar[x],
        key="select_borrar"
    )
    if st.button("🗑️ Confirmar Eliminación", use_container_width=True):
        eliminar_movimiento(id_borrar)
        st.warning(f"Registro ID {id_borrar} eliminado.")
        st.rerun()
    else:
        st.info("No hay movimientos visibles en este filtro para eliminar.")