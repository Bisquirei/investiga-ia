import os
import re
import requests
import streamlit as st
from google import genai

# Configuración de la página
st.set_page_config(page_title="InvestigaIA", page_icon="🔎", layout="centered")
st.title("🔎 InvestigaIA")
st.caption("Asistente de investigación con búsqueda web en tiempo real")

# Clientes y claves
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not TAVILY_API_KEY or not GEMINI_API_KEY:
    st.error("Faltan las variables de entorno TAVILY_API_KEY o GEMINI_API_KEY.")
    st.stop()

client = genai.Client(api_key=GEMINI_API_KEY)

# Estado de sesión
MAX_CONSULTAS = 5
if "mensajes" not in st.session_state:
    st.session_state.mensajes = []
if "consultas_usadas" not in st.session_state:
    st.session_state.consultas_usadas = 0

# Barra lateral
with st.sidebar:
    modo = st.radio(
        "Modo de respuesta",
        ["Resumen rápido", "Investigación profunda", "Comparador"],
    )
    restantes = max(0, MAX_CONSULTAS - st.session_state.consultas_usadas)
    st.metric("Consultas restantes", restantes)
    if st.button("Limpiar historial"):
        st.session_state.mensajes = []
        st.rerun()


def es_saludo(texto: str) -> bool:
    """Detecta si el mensaje es solo un saludo corto sin una pregunta de investigación."""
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


def sintetizar_con_gemini(pregunta: str, modo: str, fuentes: list[dict]) -> str:
    contexto = "\n\n".join(
        f"[{i+1}] {f.get('title', 'Sin título')} ({f.get('url', '')})\n{f.get('content', '')}"
        for i, f in enumerate(fuentes)
    )
    instrucciones = {
        "Resumen rápido": "Responde en español de forma clara, directa y breve usando viñetas. Cita las fuentes con [1], [2], etc.",
        "Investigación profunda": "Redacta un análisis detallado y bien estructurado en español con subtítulos. Cita las fuentes con [1], [2], etc.",
        "Comparador": "Compara las opciones o posturas encontradas en una tabla Markdown y concluye con puntos clave. Cita las fuentes con [1], [2], etc.",
    }
    prompt = f"""Eres un asistente de investigación. Usa únicamente la información de las fuentes proporcionadas.
Instrucción de formato: {instrucciones[modo]}

Pregunta del usuario: {pregunta}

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


# Mostrar historial
for msg in st.session_state.mensajes:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# Entrada del usuario
if pregunta := st.chat_input("¿Qué quieres investigar hoy?"):
    st.session_state.mensajes.append({"role": "user", "content": pregunta})
    with st.chat_message("user"):
        st.markdown(pregunta)

    with st.chat_message("assistant"):
        if es_saludo(pregunta):
            respuesta = (
                "¡Hola! 👋 Soy **InvestigaIA**. Escribe cualquier tema, duda o comparación "
                "que quieras investigar y buscaré fuentes actualizadas en internet para resumírtelas."
            )
            st.markdown(respuesta)
        elif st.session_state.consultas_usadas >= MAX_CONSULTAS:
            respuesta = "Has alcanzado el límite de consultas por sesión. Recarga la página si necesitas hacer más."
            st.warning(respuesta)
        else:
            with st.status("Investigando...", expanded=True) as status:
                st.write("Consultando Tavily...")
                fuentes = buscar_tavily(pregunta, profundo=(modo == "Investigación profunda"))
                st.write(f"Sintetizando {len(fuentes)} fuentes con Gemini...")
                respuesta = sintetizar_con_gemini(pregunta, modo, fuentes)
                status.update(label="Investigación completada", state="complete", expanded=False)

            st.markdown(respuesta)
            if fuentes:
                with st.expander("Ver fuentes consultadas"):
                    for i, f in enumerate(fuentes, 1):
                        st.markdown(f"**[{i}] [{f.get('title', 'Fuente')}]({f.get('url', '')})**")

            st.session_state.consultas_usadas += 1

    st.session_state.mensajes.append({"role": "assistant", "content": respuesta})
