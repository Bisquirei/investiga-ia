import os
import re
import time
import uuid
import requests
import streamlit as st
from google import genai

# 1. Configuración de la página (debe ir siempre primero)
st.set_page_config(
    page_title="InvestigaIA · Buscador Inteligente",
    page_icon="✨",
    layout="wide",
    initial_sidebar_state="expanded",
)

# 2. CSS personalizado para darle vida y estilo moderno tipo ChatGPT
st.markdown(
    """
    <style>
    /* Fondo y tipografía general */
    .stApp {
        background: radial-gradient(circle at top right, #161b2e 0%, #0d101b 55%, #090b12 100%);
        color: #e2e8f0;
    }

    /* Barra lateral */
    [data-testid="stSidebar"] {
        background-color: #0b0e17;
        border-right: 1px solid rgba(255, 255, 255, 0.08);
    }

    /* Botón de Nuevo Chat destacado */
    .new-chat-btn button {
        background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%) !important;
        color: white !important;
        border: none !important;
        border-radius: 10px !important;
        font-weight: 600 !important;
        padding: 0.55rem 1rem !important;
        box-shadow: 0 4px 14px rgba(124, 58, 237, 0.35);
        transition: all 0.2s ease;
    }
    .new-chat-btn button:hover {
        transform: translateY(-1px);
        box-shadow: 0 6px 20px rgba(124, 58, 237, 0.5);
    }

    /* Botones de historial en sidebar */
    .chat-item button {
        text-align: left !important;
        justify-content: flex-start !important;
        background-color: rgba(255, 255, 255, 0.03) !important;
        border: 1px solid rgba(255, 255, 255, 0.06) !important;
        border-radius: 8px !important;
        color: #cbd5e1 !important;
        font-size: 0.88rem !important;
        padding: 0.45rem 0.75rem !important;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    .chat-item button:hover {
        background-color: rgba(124, 58, 237, 0.15) !important;
        border-color: rgba(124, 58, 237, 0.4) !important;
        color: #ffffff !important;
    }

    /* Tarjeta Hero de bienvenida */
    .hero-box {
        background: linear-gradient(135deg, rgba(79, 70, 229, 0.14) 0%, rgba(124, 58, 237, 0.08) 100%);
        border: 1px solid rgba(139, 92, 246, 0.25);
        border-radius: 16px;
        padding: 2rem;
        text-align: center;
        margin: 1.5rem auto 2rem auto;
        max-width: 720px;
    }
    .hero-title {
        font-size: 2.1rem;
        font-weight: 800;
        background: linear-gradient(90deg, #a5b4fc, #c084fc, #38bdf8);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0.4rem;
    }
    .hero-sub {
        color: #94a3b8;
        font-size: 1rem;
        margin-bottom: 0;
    }

    /* Burbujas de chat */
    [data-testid="stChatMessage"] {
        background-color: rgba(255, 255, 255, 0.03);
        border: 1px solid rgba(255, 255, 255, 0.06);
        border-radius: 14px;
        padding: 1rem 1.2rem;
        margin-bottom: 0.8rem;
    }

    /* Etiqueta de estado/cuota */
    .quota-pill {
        background: rgba(56, 189, 248, 0.12);
        border: 1px solid rgba(56, 189, 248, 0.3);
        color: #7dd3fc;
        padding: 0.4rem 0.75rem;
        border-radius: 8px;
        font-size: 0.82rem;
        text-align: center;
        margin-top: 0.5rem;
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

MAX_CONSULTAS = 5
VENTANA_RECARGA_SEG = 30 * 60  # 30 minutos

# 4. Identificador de visitante persistente en URL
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

# Migración segura si ya existía una sesión vieja en caché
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
# Revisar recarga de 30 minutos
ahora = time.time()
if user_data["reset_at"] is not None and ahora >= user_data["reset_at"]:
    user_data["consultas_usadas"] = 0
    user_data["reset_at"] = None


def formato_restante(segundos: float) -> str:
    total = max(0, int(segundos))
    mins, segs = divmod(total, 60)
    return f"{mins:02d}:{segs:02d}"


def crear_nuevo_chat():
    nuevo_id = uuid.uuid4().hex[:8]
    user_data["chats"][nuevo_id] = {
        "titulo": "Nueva investigación",
        "mensajes": [],
        "actualizado": time.time(),
    }
    user_data["chat_activo"] = nuevo_id


# Asegurar que siempre exista un chat activo válido
if user_data["chat_activo"] not in user_data["chats"]:
    if user_data["chats"]:
        user_data["chat_activo"] = next(iter(user_data["chats"]))
    else:
        crear_nuevo_chat()

# 5. Barra lateral estilo ChatGPT (Conversaciones recientes + controles)
with st.sidebar:
    st.markdown("### ✨ InvestigaIA")
    st.markdown('<div class="new-chat-btn">', unsafe_allow_html=True)
    if st.button("＋ Nueva investigación", use_container_width=True):
        crear_nuevo_chat()
        st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("---")
    st.caption("💬 CONVERSACIONES RECIENTES")

    # Ordenar chats del más reciente al más antiguo
    chats_ordenados = sorted(
        user_data["chats"].items(),
        key=lambda item: item[1]["actualizado"],
        reverse=True,
    )

    for cid, info in chats_ordenados:
        es_actual = cid == user_data["chat_activo"]
        icono = "🟣" if es_actual else "💬"
        etiqueta = f"{icono} {info['titulo']}"
        col_chat, col_del = st.columns([0.82, 0.18])
        with col_chat:
            st.markdown('<div class="chat-item">', unsafe_allow_html=True)
            if st.button(etiqueta, key=f"sel_{cid}", use_container_width=True):
                user_data["chat_activo"] = cid
                st.rerun()
            st.markdown("</div>", unsafe_allow_html=True)
        with col_del:
            if st.button("🗑️", key=f"del_{cid}", help="Borrar conversación"):
                del user_data["chats"][cid]
                if not user_data["chats"]:
                    crear_nuevo_chat()
                elif user_data["chat_activo"] == cid:
                    user_data["chat_activo"] = next(iter(user_data["chats"]))
                st.rerun()

    st.markdown("---")
    modo = st.radio(
        "🎛️ Modo de análisis",
        ["Resumen rápido", "Investigación profunda", "Comparador"],
    )

    restantes = max(0, MAX_CONSULTAS - user_data["consultas_usadas"])
    st.markdown(
        f'<div class="quota-pill">⚡ Consultas disponibles: <b>{restantes}/{MAX_CONSULTAS}</b> · Visitas: <b>{user_data["visitas"]}</b></div>',
        unsafe_allow_html=True,
    )

    if user_data["reset_at"] is not None and ahora < user_data["reset_at"]:
        rest_str = formato_restante(user_data["reset_at"] - ahora)
        st.warning(f"⏳ Próxima recarga en 30 min (**{rest_str}**)")


# Funciones auxiliares de IA y búsqueda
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

    resumen_previo = "\n".join(
        f"{m['role']}: {m['content'][:280]}" for m in ultimos
    )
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


# 6. Área principal del chat activo
chat_actual = user_data["chats"][user_data["chat_activo"]]
mensajes_actuales = chat_actual["mensajes"]

# Pantalla de bienvenida cuando el chat está vacío
sugerencia_elegida = None
if not mensajes_actuales:
    st.markdown(
        """
        <div class="hero-box">
            <div class="hero-title">✨ InvestigaIA</div>
            <p class="hero-sub">Explora cualquier tema con búsqueda web en tiempo real, fuentes verificadas y memoria de conversación.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption("💡 Prueba alguna de estas ideas para empezar:")
    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button("🧠 ¿Qué es el amor y cómo funciona en el cerebro?", use_container_width=True):
            sugerencia_elegida = "¿Qué es el amor y cómo funciona en el cerebro?"
    with c2:
        if st.button("⚡ Compara Python vs JavaScript en 2026", use_container_width=True):
            sugerencia_elegida = "Compara Python vs JavaScript en 2026"
    with c3:
        if st.button("🌌 Últimos descubrimientos del telescopio James Webb", use_container_width=True):
            sugerencia_elegida = "Últimos descubrimientos del telescopio James Webb"

# Mostrar historial del chat activo
for msg in mensajes_actuales:
    avatar = "🧑" if msg["role"] == "user" else "✨"
    with st.chat_message(msg["role"], avatar=avatar):
        st.markdown(msg["content"])

# Entrada del usuario (por teclado o por botón de sugerencia)
prompt_usuario = st.chat_input("Escribe tu pregunta o sigue el tema actual...")
pregunta = sugerencia_elegida or prompt_usuario

if pregunta:
    # Asignar título automático al chat con la primera pregunta real
    if chat_actual["titulo"] == "Nueva investigación" and not es_saludo(pregunta):
        titulo_limpio = pregunta.strip()
        chat_actual["titulo"] = (titulo_limpio[:28] + "...") if len(titulo_limpio) > 28 else titulo_limpio

    chat_actual["actualizado"] = time.time()
    mensajes_actuales.append({"role": "user", "content": pregunta})

    with st.chat_message("user", avatar="🧑"):
        st.markdown(pregunta)

    with st.chat_message("assistant", avatar="✨"):
        ahora = time.time()
        if user_data["reset_at"] is not None and ahora < user_data["reset_at"]:
            rest_str = formato_restante(user_data["reset_at"] - ahora)
            respuesta = f"⏳ Has alcanzado el límite de consultas. Próxima recarga en 30 minutos (faltan **{rest_str}**)."
            st.warning(respuesta)
        elif es_saludo(pregunta):
            respuesta = (
                "¡Hola! 👋 Soy **InvestigaIA**. Pregúntame lo que quieras investigar "
                "y seguiré el hilo de nuestra charla sin cambiar de tema."
            )
            st.markdown(respuesta)
        else:
            with st.status("🔎 Investigando en la web...", expanded=True) as status:
                st.write("🧠 Analizando contexto de la conversación...")
                query_efectiva = construir_query_con_contexto(pregunta, mensajes_actuales[:-1])
                st.write(f"🌐 Buscando fuentes: `{query_efectiva}`")
                fuentes = buscar_tavily(query_efectiva, profundo=(modo == "Investigación profunda"))
                st.write(f"✍️ Redactando respuesta con {len(fuentes)} fuentes...")
                respuesta = sintetizar_con_gemini(
                    pregunta, query_efectiva, modo, fuentes, mensajes_actuales[:-1]
                )
                status.update(label="✅ Investigación lista", state="complete", expanded=False)

            st.markdown(respuesta)
            if fuentes:
                with st.expander("📚 Ver fuentes consultadas"):
                    for i, f in enumerate(fuentes, 1):
                        st.markdown(f"**[{i}] [{f.get('title', 'Fuente')}]({f.get('url', '')})**")

            user_data["consultas_usadas"] += 1
            if user_data["consultas_usadas"] >= MAX_CONSULTAS:
                user_data["reset_at"] = time.time() + VENTANA_RECARGA_SEG
                st.info("⏳ Has agotado tus consultas. Próxima recarga en 30 minutos.")

    mensajes_actuales.append({"role": "assistant", "content": respuesta})
    if sugerencia_elegida:
        st.rerun()
