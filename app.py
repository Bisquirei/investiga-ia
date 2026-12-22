import os
import re
import time
import uuid
import requests
import streamlit as st
import streamlit.components.v1 as components
from google import genai

# 1. Configuración de página
st.set_page_config(
    page_title="InvestigaIA",
    page_icon="✨",
    layout="wide",
    initial_sidebar_state="expanded",
)

# 2. CSS estilo sidebar limpia (inspirada en Gemini)
st.markdown(
    """
    <style>
    .stApp {
        background: #0e1117;
        color: #e6edf3;
    }

    [data-testid="stSidebar"] {
        background: #13161d;
        border-right: 1px solid rgba(255, 255, 255, 0.08);
    }

    [data-testid="stSidebar"] .block-container {
        padding-top: 1rem;
        padding-bottom: 1rem;
        padding-left: 0.75rem;
        padding-right: 0.75rem;
    }

    .main .block-container {
        max-width: 840px;
        padding-top: 1.8rem;
        padding-bottom: 5rem;
    }

    /* Botón Nuevo chat limpio */
    .new-chat-wrap button {
        background: transparent !important;
        border: 1px solid rgba(255, 255, 255, 0.12) !important;
        color: #e6edf3 !important;
        border-radius: 999px !important;
        font-weight: 500 !important;
        text-align: left !important;
        justify-content: flex-start !important;
        padding: 0.45rem 0.9rem !important;
    }
    .new-chat-wrap button:hover {
        background: rgba(255, 255, 255, 0.07) !important;
    }

    /* Lista vertical de conversaciones (sin columnas rotas) */
    .conv-item button {
        width: 100% !important;
        text-align: left !important;
        justify-content: flex-start !important;
        background: transparent !important;
        border: none !important;
        border-radius: 999px !important;
        color: #c9d1d9 !important;
        font-size: 0.86rem !important;
        font-weight: 400 !important;
        padding: 0.42rem 0.85rem !important;
        margin-bottom: 0.12rem !important;
        white-space: nowrap !important;
        overflow: hidden !important;
        text-overflow: ellipsis !important;
    }
    .conv-item button:hover {
        background: rgba(255, 255, 255, 0.06) !important;
        color: #ffffff !important;
    }
    .conv-active button {
        background: rgba(138, 180, 248, 0.16) !important;
        color: #d2e3fc !important;
        font-weight: 600 !important;
    }

    /* Encabezado principal */
    .app-header {
        display: flex;
        align-items: baseline;
        justify-content: space-between;
        gap: 1rem;
        padding-bottom: 0.85rem;
        margin-bottom: 1.3rem;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    }
    .app-title {
        font-size: 1.35rem;
        font-weight: 700;
        margin: 0;
        color: #f0f6fc;
    }
    .app-subtitle {
        font-size: 0.85rem;
        color: #8b949e;
        margin: 0.15rem 0 0 0;
    }

    [data-testid="stChatMessage"] {
        background: rgba(255, 255, 255, 0.025);
        border: 1px solid rgba(255, 255, 255, 0.06);
        border-radius: 12px;
        padding: 0.9rem 1.1rem;
        margin-bottom: 0.7rem;
    }

    .quota-box {
        background: rgba(255, 255, 255, 0.03);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 10px;
        padding: 0.55rem 0.75rem;
        font-size: 0.82rem;
        color: #c9d1d9;
        display: flex;
        justify-content: space-between;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# 3. Clientes y claves
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not TAVILY_API_KEY or not GEMINI_API_KEY:
    st.error("Faltan las variables de entorno TAVILY_API_KEY o GEMINI_API_KEY.")
    st.stop()

client = genai.Client(api_key=GEMINI_API_KEY)

MAX_CONSULTAS = 10
VENTANA_RECARGA_SEG = 30 * 60

# 4. Identificador de visitante en URL
vid = st.query_params.get("vid")
if not vid:
    vid = uuid.uuid4().hex[:12]
    st.query_params["vid"] = vid


@st.cache_resource
def get_store() -> dict:
    return {}


store = get_store()
if vid not in store:
    primer_chat_id = uuid.uuid4().hex[:8]
    store[vid] = {
        "visitas": 0,
        "consultas_usadas": 0,
        "reset_at": None,
        "chat_activo": primer_chat_id,
        "chats": {
            primer_chat_id: {
                "titulo": "Nueva investigación",
                "mensajes": [],
                "actualizado": time.time(),
            }
        },
    }

if "visita_contada" not in st.session_state:
    store[vid]["visitas"] += 1
    st.session_state.visita_contada = True

user_data = store[vid]

# Migración segura si existe sesión previa en caché
user_data.setdefault("visitas", 0)
user_data.setdefault("consultas_usadas", 0)
user_data.setdefault("reset_at", None)

if "chats" not in user_data or not isinstance(user_data["chats"], dict) or not user_data["chats"]:
    primer_chat_id = uuid.uuid4().hex[:8]
    mensajes_previos = user_data.pop("mensajes", [])
    user_data["chats"] = {
        primer_chat_id: {
            "titulo": "Investigación anterior" if mensajes_previos else "Nueva investigación",
            "mensajes": mensajes_previos,
            "actualizado": time.time(),
        }
    }
    user_data["chat_activo"] = primer_chat_id

if user_data.get("chat_activo") not in user_data["chats"]:
    user_data["chat_activo"] = next(iter(user_data["chats"]))

# Revisar recarga de 30 min
ahora = time.time()
if user_data["reset_at"] is not None and ahora >= user_data["reset_at"]:
    user_data["consultas_usadas"] = 0
    user_data["reset_at"] = None


def formato_restante(segundos: float) -> str:
    total = max(0, int(segundos))
    mins, segs = divmod(total, 60)
    return f"{mins:02d}:{segs:02d}"


def render_countdown_js(reset_at: float, label: str = "Recarga", height: int = 46):
    restante = max(0, int(reset_at - time.time()))
    html = f"""
    <div style="
        font-family: system-ui, -apple-system, sans-serif;
        background: rgba(210, 153, 34, 0.14);
        border: 1px solid rgba(210, 153, 34, 0.38);
        color: #f2cc60;
        padding: 8px 11px;
        border-radius: 10px;
        font-size: 12.5px;
        display: flex;
        justify-content: space-between;
        align-items: center;
    ">
        <span>{label}</span>
        <b id="cd-timer" style="font-variant-numeric: tabular-nums;">--:--</b>
    </div>
    <script>
        (function() {{
            let secs = {restante};
            const el = document.getElementById("cd-timer");
            function draw() {{
                const s = Math.max(0, secs);
                const m = String(Math.floor(s / 60)).padStart(2, "0");
                const r = String(s % 60).padStart(2, "0");
                el.textContent = m + ":" + r;
                if (s <= 0) {{
                    clearInterval(iv);
                    el.textContent = "00:00";
                    window.parent.location.reload();
                }}
                secs -= 1;
            }}
            draw();
            const iv = setInterval(draw, 1000);
        }})();
    </script>
    """
    components.html(html, height=height)


def crear_nuevo_chat():
    nuevo_id = uuid.uuid4().hex[:8]
    user_data["chats"][nuevo_id] = {
        "titulo": "Nueva investigación",
        "mensajes": [],
        "actualizado": time.time(),
    }
    user_data["chat_activo"] = nuevo_id


# 5. Barra lateral ordenada estilo Gemini
with st.sidebar:
    st.markdown("#### ✨ InvestigaIA")

    st.markdown('<div class="new-chat-wrap">', unsafe_allow_html=True)
    if st.button("✎  Nuevo chat", use_container_width=True):
        crear_nuevo_chat()
        st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

    with st.popover("⚙  Modo de análisis", use_container_width=True):
        modo = st.radio(
            "Selecciona el estilo",
            ["Resumen rápido", "Investigación profunda", "Comparador"],
            index=["Resumen rápido", "Investigación profunda", "Comparador"].index(
                st.session_state.get("modo_guardado", "Resumen rápido")
            ),
        )
        st.session_state["modo_guardado"] = modo

    modo = st.session_state.get("modo_guardado", "Resumen rápido")

    st.markdown("---")
    st.caption("Todo")

    chats_ordenados = sorted(
        user_data["chats"].items(),
        key=lambda item: item[1]["actualizado"],
        reverse=True,
    )

    for cid, info in chats_ordenados:
        es_actual = cid == user_data["chat_activo"]
        clase = "conv-item conv-active" if es_actual else "conv-item"
        st.markdown(f'<div class="{clase}">', unsafe_allow_html=True)
        if st.button(info["titulo"], key=f"sel_{cid}", use_container_width=True):
            user_data["chat_activo"] = cid
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

    with st.popover("⋮  Gestionar chat activo", use_container_width=True):
        chat_activo_info = user_data["chats"][user_data["chat_activo"]]
        st.caption(f"Actual: {chat_activo_info['titulo']}")
        if st.button("Eliminar este chat", use_container_width=True):
            del user_data["chats"][user_data["chat_activo"]]
            if not user_data["chats"]:
                crear_nuevo_chat()
            else:
                user_data["chat_activo"] = next(iter(user_data["chats"]))
            st.rerun()

    st.markdown("---")
    restantes = max(0, MAX_CONSULTAS - user_data["consultas_usadas"])
    st.markdown(
        f'<div class="quota-box"><span>Consultas</span><b>{restantes}/{MAX_CONSULTAS}</b></div>',
        unsafe_allow_html=True,
    )
    st.caption(f"Visitas: {user_data['visitas']} · ID: {vid}")

    if user_data["reset_at"] is not None and ahora < user_data["reset_at"]:
        st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
        render_countdown_js(user_data["reset_at"])


# 6. Funciones auxiliares
def es_saludo(texto: str) -> bool:
    limpio = re.sub(r"[¡!¿?.,;:]", "", texto.lower()).strip()
    saludos = {
        "hola", "holi", "holaa", "holaaa", "hey", "ey", "hello", "hi",
        "buenas", "buenos dias", "buenos días", "buenas tardes", "buenas noches",
        "que onda", "qué onda", "que tal", "qué tal", "que pasa", "qué pasa",
        "saludos", "wena", "buen dia", "buen día", "alo", "aló", "ola",
    }
    if limpio in saludos:
        return True
    palabras = limpio.split()
    if len(palabras) <= 4 and any(
        limpio.startswith(s + " ") for s in ("hola", "hey", "buenas", "que onda", "qué onda", "que tal", "qué tal")
    ):
        return True
    return False


def construir_query_con_contexto(pregunta: str, historial: list[dict]) -> str:
    ultimos = historial[-6:]
    if not ultimos:
        return pregunta

    resumen_previo = "\n".join(f"{m['role']}: {m['content'][:280]}" for m in ultimos)
    prompt = f"""Reescribe la última pregunta del usuario para que sea una consulta de búsqueda web autocontenida,
manteniendo ESTRICTAMENTE el mismo tema y entidad de la conversación anterior. No cambies de tema.
Devuelve SOLO la consulta final (máximo 15 palabras).

Conversación reciente:
{resumen_previo}

Nueva pregunta: {pregunta}
Consulta de búsqueda:"""
    try:
        resp = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )
        query = (resp.text or "").strip().strip('"')
        return query if query else pregunta
    except Exception:
        return pregunta


def buscar_tavily(query: str, profundo: bool = False) -> list[dict]:
    url = "https://api.tavily.com/search"
    payload = {
        "api_key": TAVILY_API_KEY,
        "query": query,
        "search_depth": "advanced" if profundo else "basic",
        "max_results": 6 if profundo else 4,
    }
    resp = requests.post(url, json=payload, timeout=20)
    resp.raise_for_status()
    return resp.json().get("results", [])


def sintetizar_con_gemini(pregunta: str, query_usada: str, modo: str, fuentes: list[dict], historial: list[dict]) -> str:
    contexto = "\n\n".join(
        f"[{i+1}] {f.get('title', 'Sin título')} ({f.get('url', '')})\n{f.get('content', '')}"
        for i, f in enumerate(fuentes)
    )
    memoria = "\n".join(
        f"{'Usuario' if m['role'] == 'user' else 'Asistente'}: {m['content'][:400]}"
        for m in historial[-6:]
    )
    instrucciones = {
        "Resumen rápido": "Responde en español de forma clara, directa y breve usando viñetas. Cita las fuentes con [1], [2], etc.",
        "Investigación profunda": "Redacta un análisis detallado y bien estructurado en español con subtítulos. Cita las fuentes con [1], [2], etc.",
        "Comparador": "Compara las opciones o posturas encontradas en una tabla Markdown y concluye con puntos clave. Cita las fuentes con [1], [2], etc.",
    }
    prompt = f"""Eres un asistente de investigación. Continúa el hilo exacto de la conversación sin desviarte a otros temas.
Usa las fuentes proporcionadas para respaldar los hechos y cita con [1], [2], etc.
Instrucción de formato: {instrucciones[modo]}

Historial reciente:
{memoria}

Pregunta actual: {pregunta}
Consulta de búsqueda aplicada: {query_usada}

Fuentes:
{contexto}
"""
    try:
        resp = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )
        return resp.text
    except Exception as e:
        return f"Hubo un problema al generar la respuesta con Gemini: `{e}`"


# 7. Área principal
chat_actual = user_data["chats"][user_data["chat_activo"]]
mensajes_actuales = chat_actual["mensajes"]

st.markdown(
    f"""
    <div class="app-header">
        <div>
            <h1 class="app-title">InvestigaIA</h1>
            <p class="app-subtitle">Búsqueda web con fuentes y memoria de conversación</p>
        </div>
        <span style="font-size:0.82rem;color:#8b949e;">{modo}</span>
    </div>
    """,
    unsafe_allow_html=True,
)

sugerencia_elegida = None
if not mensajes_actuales:
    st.caption("Sugerencias para empezar")
    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button("¿Qué es el amor y cómo funciona?", use_container_width=True):
            sugerencia_elegida = "¿Qué es el amor y cómo funciona en el cerebro?"
    with c2:
        if st.button("Python vs JavaScript en 2026", use_container_width=True):
            sugerencia_elegida = "Compara Python vs JavaScript en 2026"
    with c3:
        if st.button("Novedades del James Webb", use_container_width=True):
            sugerencia_elegida = "Últimos descubrimientos del telescopio James Webb"

for msg in mensajes_actuales:
    avatar = "🧑" if msg["role"] == "user" else "✨"
    with st.chat_message(msg["role"], avatar=avatar):
        st.markdown(msg["content"])

prompt_usuario = st.chat_input("Escribe tu pregunta o continúa el tema...")
pregunta = sugerencia_elegida or prompt_usuario

if pregunta:
    ahora = time.time()

    if user_data["reset_at"] is not None and ahora >= user_data["reset_at"]:
        user_data["consultas_usadas"] = 0
        user_data["reset_at"] = None

    if user_data["consultas_usadas"] >= MAX_CONSULTAS:
        if user_data["reset_at"] is None:
            user_data["reset_at"] = ahora + VENTANA_RECARGA_SEG
        rest_str = formato_restante(user_data["reset_at"] - ahora)
        msg_limite = f"Límite alcanzado (10/10). Próxima recarga en 30 minutos (faltan **{rest_str}**)."
        mensajes_actuales.append({"role": "user", "content": pregunta})
        mensajes_actuales.append({"role": "assistant", "content": msg_limite})
        with st.chat_message("user", avatar="🧑"):
            st.markdown(pregunta)
        with st.chat_message("assistant", avatar="✨"):
            st.warning(msg_limite)
        if sugerencia_elegida:
            st.rerun()
        st.stop()

    # Cada mensaje enviado cuenta como 1 consulta sin importar el chat
    user_data["consultas_usadas"] += 1
    if user_data["consultas_usadas"] >= MAX_CONSULTAS and user_data["reset_at"] is None:
        user_data["reset_at"] = ahora + VENTANA_RECARGA_SEG

    if chat_actual["titulo"] == "Nueva investigación" and not es_saludo(pregunta):
        titulo_limpio = pregunta.strip()
        chat_actual["titulo"] = (titulo_limpio[:34] + "...") if len(titulo_limpio) > 34 else titulo_limpio

    chat_actual["actualizado"] = ahora
    mensajes_actuales.append({"role": "user", "content": pregunta})

    with st.chat_message("user", avatar="🧑"):
        st.markdown(pregunta)

    with st.chat_message("assistant", avatar="✨"):
        if es_saludo(pregunta):
            respuesta = (
                "¡Hola! Escribe lo que quieras investigar y mantendré el hilo de la conversación."
            )
            st.markdown(respuesta)
        else:
            with st.status("Investigando...", expanded=False) as status:
                query_efectiva = construir_query_con_contexto(pregunta, mensajes_actuales[:-1])
                fuentes = buscar_tavily(query_efectiva, profundo=(modo == "Investigación profunda"))
                respuesta = sintetizar_con_gemini(
                    pregunta, query_efectiva, modo, fuentes, mensajes_actuales[:-1]
                )
                status.update(label="Listo", state="complete", expanded=False)

            st.markdown(respuesta)
            if fuentes:
                with st.expander(f"Fuentes ({len(fuentes)})"):
                    for i, f in enumerate(fuentes, 1):
                        st.markdown(f"[{i}] [{f.get('title', 'Fuente')}]({f.get('url', '')})")

        if user_data["consultas_usadas"] >= MAX_CONSULTAS:
            rest_str = formato_restante(user_data["reset_at"] - time.time())
            st.info(f"Has usado tus 10 consultas. Próxima recarga en 30 minutos (**{rest_str}**).")

    mensajes_actuales.append({"role": "assistant", "content": respuesta})
    if sugerencia_elegida:
        st.rerun()
