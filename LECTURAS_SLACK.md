# Lecturas de occamai y posibles temas de paper

Fecha de revisión: 2 de noviembre de 2026 (America/Los_Angeles).
Objetivo confirmado por Miranda: estamos eligiendo el tema del paper.

Actualización del 4 de noviembre: la [lectura técnica](LECTURA_TECNICA_OCCAMAI.md) amplía estas notas, y la [propuesta para USF](PROPUESTA_RESEARCH_USF.md) ajusta las recomendaciones al syllabus de primavera 2027.

## Alcance de la revisión

Se revisaron los mensajes visibles de los ocho canales de la captura en la app de Slack. El conector no encontró este workspace; la lectura se hizo directamente en **occamai**. En general, Slack avisó que el historial de más de 90 días está oculto por el plan gratuito. Este inventario no representa un archivo histórico completo.

Se hizo una primera lectura técnica de los tres papers de arXiv enlazados directamente: método, resultados, límites y algunos apéndices relevantes. También se leyó el artículo de HackerNoon y se consultó una metodología de Transformer Circuits. Las lecturas adicionales y los accesos parciales están identificados abajo. No se ejecutaron experimentos ni se verificó todavía la reproducción de los resultados.

## Qué compartió George

| Canal | Material visible relevante | Fuente en Slack |
|---|---|---|
| interpretability | Artículo sobre representaciones contextuales; paper de sparse autoencoders; portal Transformer Circuits; CircuitLasso. | [Artículo](https://occamai.slack.com/archives/C0CCHTQH7GF/p1793212939144809), [SAEs](https://occamai.slack.com/archives/C0CCHTQH7GF/p1793305723440119), [portal](https://occamai.slack.com/archives/C0CCHTQH7GF/p1793305787221349), [CircuitLasso](https://occamai.slack.com/archives/C0CCHTQH7GF/p1793305850915849) |
| superintelligence | Definición de mejora recursiva; cita de una noticia que enlaza TasteVal. | [RSI](https://occamai.slack.com/archives/C0CCWV9RB2N/p1793201670260829), [TasteVal](https://occamai.slack.com/archives/C0CCWV9RB2N/p1793201755823599) |
| physics_and_cfd | Tutorial de Transolver en PDEBench. | [Mensaje](https://occamai.slack.com/archives/C0CC31GV7CP/p1793111041884869) |
| large_and_small_language_models | Clase de Nathan Lambert sobre modelos abiertos; noticia técnica de NVIDIA; promoción de entrenamiento de Fireworks. | [Clase](https://occamai.slack.com/archives/C0CCQPR4KL4/p1793200445830459), [NVIDIA](https://occamai.slack.com/archives/C0CCQPR4KL4/p1793201340169819), [Fireworks](https://occamai.slack.com/archives/C0CCQPR4KL4/p1793196976997779) |
| ai_and_mathematics | Noticia sobre una afirmación relacionada con Exponential Time Hypothesis, acompañada de una pregunta sobre P=NP. No se verificó esa afirmación matemática. | [Mensaje](https://occamai.slack.com/archives/C0CDQPHPMB2/p1793197992849649) |
| alignment_and_guardrails | Noticia con declaraciones de Satya Nadella sobre alignment; sin paper académico visible en ese mensaje. | [Mensaje](https://occamai.slack.com/archives/C0CCGDK2Z7G/p1793111066948129) |
| robotics | Noticias sobre entrenamiento en simulación, Machenta y enseñanza de tareas a robots. | [Enlace](https://occamai.slack.com/archives/C0CCD3M8R8V/p1793155571392369), [comentario y enlaces](https://occamai.slack.com/archives/C0CCD3M8R8V/p1793155746990979) |
| general | Noticia de inversión vinculada a superinteligencia; sin paper académico relevante entre los mensajes recientes visibles. | [Mensaje](https://occamai.slack.com/archives/C1E25KME1/p1793200823039669) |

La señal personal más clara: después del paper de SAEs, George dice que trabaja en eso. Sobre CircuitLasso, dice que está en su lista de lectura y que combina ambos enfoques. **Mi interpretación** es que la conexión entre features y circuitos es el mejor punto inicial para conversar con él; no es una decisión de tema que él haya comunicado explícitamente.

## Notas de lectura

### 1. Sparse autoencoders

[Cunningham et al., Sparse Autoencoders Find Highly Interpretable Features in Language Models, 2023, v3](https://arxiv.org/html/2309.08600v3).

**Pregunta:** ¿podemos descomponer activaciones mezcladas en características más comprensibles?

Entrenan un autoencoder con reconstrucción y penalización de sparsity sobre activaciones de Pythia. Evalúan interpretabilidad automática frente a neuronas, direcciones aleatorias, PCA e ICA. Usan activation patching en indirect object identification para comprobar relevancia causal.

**Resultado útil:** la descomposición puede localizar ciertos comportamientos con menos features y ediciones más pequeñas que las alternativas evaluadas.

**Límites:** el diccionario pierde información; una reconstrucción de ejemplo aumenta la perplexity de 25 a 40. La ventaja de interpretabilidad disminuye en capas tardías. El evaluador automático también tiene limitaciones.

**Para nosotros:** ofrece unidades de análisis y una prueba causal concreta. Una etiqueta semántica convincente exige validación adicional antes de usarse como explicación del comportamiento.

### 2. CircuitLasso

[Yin et al., Scalable Circuit Learning for Interpreting Large Language Models, 2026, v2](https://arxiv.org/html/2606.16939v2).

**Pregunta:** ¿cómo aprender relaciones entre muchas features sin intervenir individualmente sobre cada conexión?

Ajustan regresiones dispersas a activaciones, restringiendo las dependencias por orden de cómputo. En InterpBench reportan precisión estructural comparable a EAP-ig con aproximadamente tres veces menos tiempo. Exploran features de SAEs y una aplicación de generalización.

**Límite central:** el modelo lineal resume dependencias; sus coeficientes no son efectos causales exactos. El trazado cualitativo completo se concentra en GPT-2 small. Las ablaciones de nodos se hacen en el LLM, mientras que las de aristas descritas en D.5 operan en el surrogate lineal.

**Para nosotros:** es un punto de partida para evaluar transferencia y fidelidad de las relaciones propuestas. El paper ya incluye validación por ablación; una contribución debe ir más allá de repetirla.

### 3. TasteVal

[Jaffe y Sherburn, TasteVal, 2026, v2](https://arxiv.org/html/2610.06824v2).

**Pregunta:** ¿qué tan eficientemente un sistema propone experimentos y aprende de sus resultados, dado un problema fijo?

Separan el investigador de un implementador fijo. Comparan modelos con expertos mediante ocho tareas y presupuestos iguales de cómputo experimental. El mejor modelo reporta un multiplicador de eficiencia de 2,3 frente a su referencia experta, con intervalo de confianza amplio.

**Límites:** las tareas no se publican; el benchmark no mide selección de problemas y favorece ciclos de evaluación rápidos y verificables. Los autores observan dificultades de algunos modelos al distinguir mejoras de variación entre ejecuciones. Las extrapolaciones a investigación de frontera requieren supuestos adicionales.

**Para nosotros:** inspira una evaluación pública de juicio experimental, especialmente de decisiones ante resultados ruidosos. No permite concluir superioridad general de la IA en ciencia.

### 4. Representaciones contextuales

[Lian Kim, Tracing Contextual Token Representations Through Transformer Layers, 2026](https://hackernoon.com/tracing-contextual-token-representations-through-transformer-layers).

Es un artículo experimental, no un paper de arXiv. Sigue el token «light» en seis contextos de Pythia-160M y compara geometría entre capas. La señal depende de la métrica y del tratamiento de normas. El propio artículo reconoce que vocabulario y construcción de las frases confunden la interpretación como sentido léxico. Su segunda evaluación compara sistemas de clasificación distintos y no aísla el efecto causal del formato de salida.

**Para nosotros:** es una motivación accesible para diseñar pares de contexto mejor controlados y pasar de mediciones geométricas a intervenciones sobre features.

### 5. Transformer Circuits

George enlazó el [portal de investigación](https://transformer-circuits.pub/), que contiene muchos trabajos. Para aclarar la conexión metodológica consulté [Ameisen et al., Circuit Tracing, 2025](https://transformer-circuits.pub/2025/attribution-graphs/methods.html), especialmente el método, las validaciones y las limitaciones.

Construyen un modelo de reemplazo con cross-layer transcoders y grafos de atribución por prompt. Las hipótesis se contrastan mediante perturbaciones. Fijar patrones de atención limita qué mecanismos se explican, y los errores del modelo de reemplazo afectan la fidelidad.

**Para nosotros:** features y circuitos forman una agenda conectada. Conviene distinguir descomposición, interpretación semántica, interacción y validación, y medir explícitamente lo que cada paso justifica.

### 6. Física y modelos abiertos

Del [tutorial de Transolver](https://hodgesj.substack.com/p/a-beginner-friendly-transolver-benchmark) solo pude leer la parte pública: propone un experimento pequeño de Darcy en PDEBench. El resto y el notebook están bajo suscripción.

Como contexto adicional, consulté el abstract y partes del método y configuración de [Transolver](https://arxiv.org/html/2402.02366v2), y el abstract de [PDEBench](https://arxiv.org/abs/2210.07182). Transolver agrupa puntos de la malla en tokens aprendidos y aplica atención entre ellos. PDEBench aporta datos y baselines de aprendizaje científico. Esta es una posible línea alternativa si queremos trabajar con física; requiere una revisión propia antes de seleccionar una pregunta.

La [clase de Nathan Lambert](https://natolambert.com/slides/2026/harvard/lecture) sirve como orientación sobre apertura de pesos, datos y código. Revisé sus secciones iniciales relevantes para reproducibilidad. La [entrada de NVIDIA](https://developer.nvidia.com/blog/nvidia-rtx-spark-powers-neural-rendering-and-ai-characters-in-games/) aporta contexto de producto, sin constituir por sí sola un fundamento experimental para nuestro paper.

## Tres preguntas candidatas

Son propuestas de esta revisión, no preguntas asignadas por George ni contribuciones cuya novedad esté comprobada. La viabilidad es relativa; no hay todavía mediciones de memoria, tiempo o costo.

| Prioridad | Pregunta | Qué mediríamos | Viabilidad inicial |
|---|---|---|---|
| 1 | ¿Cuándo se mantienen los efectos causales de features seleccionadas por CircuitLasso al cambiar el contexto? | Efectos de intervenciones en el modelo original, calidad predictiva del surrogate, transferencia y estabilidad. | Media; requiere acceso a activaciones y SAEs compatibles. |
| 2 | ¿Qué features causan la desambiguación de una palabra y cómo cambia su papel entre capas? | Predicciones bajo pares de contexto controlados e intervenciones; geometría como diagnóstico complementario. | Potencialmente alta con un modelo pequeño que resuelva la tarea. |
| 3 | ¿Pueden los LLM distinguir una mejora experimental real del ruido entre ejecuciones? | Falsos descubrimientos, decisión de replicar y calibración con presupuestos iguales. | Potencialmente alta usando resultados públicos o experimentos pequeños. |

### Candidata 1: fidelidad causal y transferencia

Propuesta inicial: trabajar con una tarea delimitada y un modelo pequeño. Cambiar por separado vocabulario irrelevante, plantilla y distractores; comprobar primero cómo cambia el comportamiento del modelo. Mantener fijo el SAE para evitar confundir inestabilidad del diccionario con cambios del mecanismo.

Aprender el mapa en un conjunto de entrenamiento y medir intervenciones sobre features en ejemplos nuevos. Comparar con selección aleatoria y un baseline de atribución de costo comparable. Si se contrastan mapas ajustados en distintas distribuciones, hacerlo como un análisis separado. Variar la regularización y repetir los ajustes con distintas muestras.

El solapamiento de features es un diagnóstico: un modelo puede resolver dos variantes con mecanismos diferentes. La evidencia decisiva debe incluir efectos sobre su salida. La novedad posible sería una evaluación controlada de transferencia y de modos de fallo; todavía falta comprobar trabajos cercanos y la implementación pública.

### Candidata 2: de contexto a mecanismo

Construir ejemplos con varias palabras ambiguas, sentidos balanceados y controles de tokenización, posición y sintaxis. Separar conjuntos por plantillas y palabras cuando la pregunta lo permita. Definir una salida que efectivamente distinga sentidos y comprobar competencia antes de interpretar activaciones.

Combinar un diagnóstico geométrico con intervenciones de features. Un resultado negativo también sería informativo: la separación geométrica podría no predecir relevancia causal. El alcance inicial debería ser un fenómeno lingüístico concreto, con replicaciones suficientes para evitar depender de ejemplos escogidos a mano.

### Candidata 3: juicio experimental ante ruido

Crear una evaluación pública con resultados de experimentos replicados. Presentar evidencia en etapas y pedir decisiones: continuar, abandonar, replicar o afirmar mejora. Reservar ejecuciones adicionales para evaluar si la conclusión se sostiene. Comparar contra reglas estadísticas simples y asignar el mismo presupuesto de observaciones a todos.

Es un posible estudio de evaluación de modelos; la propuesta no requiere construir ahora un laboratorio autónomo. Hay que definir qué incertidumbre observa cada participante y evitar que el texto del reporte revele la respuesta.

## Recomendación para conversar con George

Empezaría por la candidata 1 por su relación con sus mensajes y por tener un resultado empírico delimitable. Mantendría la candidata 2 como alternativa de alcance menor. La candidata 3 abre una agenda distinta, vinculada con evaluación de investigación.

Antes de elegir definitivamente: revisar antecedentes específicos, verificar código/checkpoints/licencias, fijar el fenómeno y la salida a explicar, y estimar recursos mediante un piloto mínimo. Todavía no hay resultados propios ni una afirmación de novedad.
