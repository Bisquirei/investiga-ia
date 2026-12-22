import os
import re
import time
import uuid
import requests
import streamlit as st
from google import genai

# Configuración de la página
st.set_page_config(page_title="InvestigaIA", page_icon="🔎", layout="centered")
st.title("🔎 InvestigaIA")
st.caption("Asistente de investigación con búsqueda web en tiempo real")

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not TAVILY_API_KEY or not GEMINI_API_KEY:
    st.error("Faltan las variables de entorno TAVILY_API_KEY o GEMINI_API_KEY.")
    st.stop()

client = genai.Client(api_key=GEMINI_API_KEY)

MAX_CONSULTAS = 5
VENTANA_RECARGA_SEG = 30 * 60  # 30 minutos

# 1) Detectar visita / mantener ID persistente en la URL para conservar historial al recargar
vid = st.query_params.get("vid")
if not vid:
    vid = uuid.uuid4().hex[:12]
    st.query_params["vid"] = vid

# Almacén en memoria del proceso (útil mientras el contenedor esté activo)
@st.cache_resource
def get_store() -> dict:
    return {}

store = get_store()
if vid not in store:
    store[vid] = {
        "visitas": 0,
        "mensajes": [],
        "consultas_usadas": 0,
        "reset_at": None,
    }

# Contar visita una sola vez por sesión de navegador
if "visita_contada" not in st.session_state:
    store[vid]["visitas"] += 1
    st.session_state.visita_contada = True

user_data = store[vid]

# Revisar si ya pasaron los 30 minutos para recargar consultas
ahora = time.time()
if user_data["reset_at"] is not None and ahora >= user_data["reset_at"]:
    user_data["consultas_usadas"] = 0
    user_data["reset_at"] = None


def formato_restante(segundos: float) -> str:
    total = max(0, int(segundos))
    mins, segs = divmod(total, 60)
    return f"{mins:02d}:{segs:02d}"


# Barra lateral
with st.sidebar:
    st.caption(f"ID de sesión: `{vid}` · Visitas: **{user_data['visitas']}**")
    modo = st.radio(
        "Modo de respuesta",
        ["Resumen rápido", "Investigación profunda", "Comparador"],
    )
    restantes = max(0, MAX_CONSULTAS - user_data["consultas_usadas"])
    st.metric("Consultas restantes", restantes)

    if user_data["reset_at"] is not None and ahora < user_data["reset_at"]:
        rest_str = formato_restante(user_data["reset_at"] - ahora)
        st.warning(f"Próxima recarga en 30 minutos (tiempo restante: **{rest_str}**).")

    if st.button("Limpiar historial"):
        user_data["mensajes"] = []
        st.rerun()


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
    """Convierte seguimientos como 'y cómo funciona exactamente' en una búsqueda anclada al tema previo."""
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


# Mostrar historial guardado
for msg in user_data["mensajes"]:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# Entrada del usuario
if pregunta := st.chat_input("¿Qué quieres investigar hoy?"):
    user_data["mensajes"].append({"role": "user", "content": pregunta})
    with st.chat_message("user"):
        st.markdown(pregunta)

    with st.chat_message("assistant"):
        ahora = time.time()
        if user_data["reset_at"] is not None and ahora < user_data["reset_at"]:
            rest_str = formato_restante(user_data["reset_at"] - ahora)
            respuesta = f"Próxima recarga en 30 minutos (faltan **{rest_str}**)."
            st.warning(respuesta)
        elif es_saludo(pregunta):
            respuesta = (
                "¡Hola! 👋 Soy **InvestigaIA**. Escribe cualquier tema, duda o comparación "
                "que quieras investigar y mantendré el hilo de lo que hablemos."
            )
            st.markdown(respuesta)
        else:
            with st.status("Investigando...", expanded=True) as status:
                st.write("Manteniendo contexto del hilo...")
                query_efectiva = construir_query_con_contexto(pregunta, user_data["mensajes"][:-1])
                st.write(f"Consultando Tavily: `{query_efectiva}`")
                fuentes = buscar_tavily(query_efectiva, profundo=(modo == "Investigación profunda"))
                st.write(f"Sintetizando {len(fuentes)} fuentes con Gemini...")
                respuesta = sintetizar_con_gemini(
                    pregunta, query_efectiva, modo, fuentes, user_data["mensajes"][:-1]
                )
                status.update(label="Investigación completada", state="complete", expanded=False)

            st.markdown(respuesta)
            if fuentes:
                with st.expander("Ver fuentes consultadas"):
                    for i, f in enumerate(fuentes, 1):
                        st.markdown(f"**[{i}] [{f.get('title', 'Fuente')}]({f.get('url', '')})**")

            user_data["consultas_usadas"] += 1
            if user_data["consultas_usadas"] >= MAX_CONSULTAS:
                user_data["reset_at"] = time.time() + VENTANA_RECARGA_SEG
                st.info("Has agotado tus consultas. Próxima recarga en 30 minutos.")

    user_data["mensajes"].append({"role": "assistant", "content": respuesta})
