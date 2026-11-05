# Lectura técnica de occamai

**Revisión: 4 de noviembre de 2026 (Pacífico).** Complementa el [inventario del 2 de noviembre](LECTURAS_SLACK.md). Para el diseño de investigación y los venues, ver la [propuesta para el directed study](PROPUESTA_RESEARCH_USF.md).

## Qué apareció en Slack

Volví a recorrer el historial visible de `#ai_and_mathematics`, `#alignment_and_guardrails`, `#general`, `#interpretability`, `#large_and_small_language_models`, `#physics_and_cfd`, `#robotics` y `#superintelligence` en la app de occamai. **No encontré otro paper publicado por George** en esos canales respecto al inventario anterior. Los tres papers enlazados por él siguen siendo Cunningham et al., CircuitLasso y TasteVal. La limitación del plan de Slack sobre el historial antiguo sigue aplicando.

El enlace nuevo relevante fue el [estudio de engaño en Among Us que publicó Miranda en #general](https://occamai.slack.com/archives/C1E25KME1/p1793859022591099). Lo incluyo como lectura aparte. Los papers encontrados por búsqueda bibliográfica abajo son fuentes externas; no se atribuyen a George.

## Papers que compartió George

### 1. Cunningham et al. — Sparse Autoencoders Find Highly Interpretable Features in Language Models

[Texto completo, v3](https://arxiv.org/html/2309.08600v3) · [Slack](https://occamai.slack.com/archives/C0CCHTQH7GF/p1793305723440119) · [Código enlazado por los autores](https://github.com/HoagyC/sparse_coding).

**Afirmación y método.** Un diccionario aprendido puede representar cada activación como combinación de unas pocas direcciones, aunque el diccionario tenga muchas. Ajustan un autoencoder ReLU con pérdida de reconstrucción y penalización L1. Comparan sus direcciones con neuronas, direcciones aleatorias, PCA e ICA. Un LLM describe cuándo se activa una feature y otro intenta predecir sus activaciones en fragmentos distintos.

**Evidencia.** En Pythia, la ventaja de interpretabilidad es más clara en capas tempranas. En *indirect object identification* (IOI), modifican coeficientes de features usando una frase contrafactual y miden cuánto se aproxima la distribución de salida a la del contrafactual. Logran el mismo acercamiento con menos features que alternativas evaluadas. §5 muestra ejemplos léxicos y de puntuación; apéndices C/G controlan el muestreo y la sparsity efectiva de las comparaciones.

**Límites.** La reconstrucción pierde información; en un caso la perplexity sube de 25 a 40 al sustituir una capa. Varios diccionarios de MLP tienen features inactivas. Interpretabilidad automática, fidelidad de reconstrucción y efecto causal son métricas distintas.

**Lectura crítica para nosotros.** Una etiqueta como «inconsistencia» no demostraría que el agente detectó evidencia insuficiente. Antes de invertir en un SAE, comprobar si un baseline de texto o metadatos explica el mismo efecto. Si George quiere estudiar activaciones, congelar el checkpoint y el SAE, separar el conjunto de descubrimiento de la validación y medir el cambio de decisión bajo una intervención. Conservar como control la misma edición en una dirección aleatoria o feature emparejada.

### 2. Yin et al. — Scalable Circuit Learning for Interpreting Large Language Models

[Texto completo, v2](https://arxiv.org/html/2606.16939v2) · [Slack](https://occamai.slack.com/archives/C0CCHTQH7GF/p1793305850915849). George lo presentó como una lectura que conecta features y circuitos.

**Afirmación y método.** CircuitLasso ajusta regresiones dispersas entre activaciones. El orden conocido de las capas restringe las conexiones posibles; no aprende ese orden de los datos. Emplea un optimizador FISTA y extiende el ajuste a features de SAEs preentrenados.

**Evidencia.** En 16 casos sintéticos de InterpBench más IOI, la variante lineal tardó 16,3 s por caso frente a 49,1 s de EAP-ig en A100, con distancias estructurales medias de 3,16 y 2,98 respectivamente. Es una comparación descriptiva. La mayoría de los errores fueron aristas omitidas. En CoLA analiza GPT-2 small y 32.768 features por capa; Bias-in-Bios prueba utilidad para generalización con clasificadores sobre features, incluso en modelos mayores.

**Límites.** Un peso de regresión ordena dependencias candidatas; no estima por sí solo un efecto causal. Las ablaciones de nodos de D.5 intervienen en el LLM; las de aristas alteran el sustituto lineal. D.2 describe la selección de regularización usando la mejor exactitud de test reportada.

**Lectura crítica para nosotros.** Si seguimos esta línea, reservar un conjunto de validación para la regularización. Probar transferencia a otra familia de frases y efecto en el modelo original, además de estabilidad de los rankings. Un grafo pequeño y fácil de leer puede perder conexiones que importan. Esta es una buena vía complementaria de investigación con George; una réplica completa en muchas capas competiría con los cuatro capstones por tiempo.

### 3. Jaffe y Sherburn — TasteVal

[Texto completo, v2](https://arxiv.org/html/2610.06824v2) · [Slack](https://occamai.slack.com/archives/C0CCWV9RB2N/p1793201755823599).

**Afirmación y método.** Aíslan la elección de experimentos en ocho tareas de I+D fijadas de antemano. Un investigador propone y un agente implementador fijo ejecuta. Usan validación visible, test oculto, hasta 40 horas de H100 por corrida y como referencia la mejor corrida experta por tarea. Distinguen cómputo para alcanzar un resultado comparable de calidad final.

**Evidencia.** Reportan 2,30× de eficiencia para el modelo destacado frente a la referencia experta (IC 95%: 1,15–4,37), frente a 1,14× de desempeño final (1,01–1,31). En §3.4, separar roles no mostró una ventaja concluyente para el modelo comparado; el agente integral consumió menos en API. §3.6 reejecuta experimentos con semillas nuevas para estimar parte del ruido.

**Límites.** Las tareas completas no se publican; se mide un problema ya elegido y un entorno con evaluación relativamente rápida. El mejor modelo se negó a una tarea y se analiza también en el subconjunto común. Las tendencias y el costo son del montaje estudiado.

**Lectura crítica para nosotros.** Fijar ejecutor y presupuesto es más útil que copiar la escala. Separar qué vio el agente, qué decidió y qué dice el evaluador independiente. Para el capstone, registrar suficientes repeticiones para no confundir una corrida favorable con un efecto del harness. Es una inspiración de método, no evidencia de que una IA pueda sustituir al investigador del proyecto.

## Lecturas complementarias

### Artículo de Lian Kim — Tracing Contextual Token Representations Through Transformer Layers

[Artículo](https://hackernoon.com/tracing-contextual-token-representations-through-transformer-layers) · [Slack](https://occamai.slack.com/archives/C0CCHTQH7GF/p1793212939144809).

Sigue la representación del mismo token, «light», en seis contextos de Pythia-160M. La separación aparente entre significados depende de si se mide norma, dirección o distancia. El segundo experimento compara exactitud y validez de salida al clasificar intenciones. Los contextos del primer ejercicio también cambian otras palabras; el segundo compara sistemas distintos, así que no aísla el formato. Para nosotros: en cada par experimental cambiar solo la información causal de interés, y distinguir una respuesta que pasa el esquema de una decisión que está respaldada por evidencia.

### Ameisen et al. — Circuit Tracing

[Metodología](https://transformer-circuits.pub/2025/attribution-graphs/methods.html) · [Portal que compartió George](https://occamai.slack.com/archives/C0CCHTQH7GF/p1793305787221349).

Los autores aproximan la computación de los MLP con transcoders y construyen grafos locales de atribución por prompt. Contrastan hipótesis con perturbaciones y examinan la fidelidad del reemplazo; fijar la atención deja fuera mecanismos que dependen de cómo se forma. Es un antecedente elegido del portal, no un paper que George haya enlazado individualmente. La lectura más cercana al módulo de LLMs es su [paper compañero, On the Biology of a Large Language Model](https://transformer-circuits.pub/2025/attribution-graphs/biology.html).

### Aryan Tyagi — Can a Lie Detector Catch an LLM That Misleads Without Lying?

[Estudio independiente](https://r-e-yawn.github.io/deception/) · [Código y datos](https://github.com/R-E-yawn/among-us-deception) · [Mensaje de Miranda](https://occamai.slack.com/archives/C1E25KME1/p1793859022591099).

A partir de 150 partidas y 483 intervenciones anotadas del impostor, el autor ajusta Qwen3.5-9B y evalúa respuestas honestas, falsas y potencialmente engañosas pero sin falsedades. Un clasificador que solo usa palabras iguala o supera al probe de activaciones. El umbral calibrado en el modelo original pasa de marcar erróneamente cerca del 5% de respuestas honestas a más del 80% en ambos modelos ajustados. No mide si un receptor efectivamente cambió de opinión. El estudio es especialmente útil por reportar el control léxico y un fallo inicial de fuga de instrucciones.

**Para el paper:** tomar la distinción entre falsedad y omisión como hipótesis experimental, sin entrenar un agente engañoso ni atribuir intención a la herramienta. El antecedente académico es [Golechha y Garriga-Alonso, Among Us: A Sandbox for Measuring and Detecting Agentic Deception](https://arxiv.org/abs/2504.04072): mide engaño en partidas y encuentra features que ayudan a detectar casos sin conseguir que el modelo mienta menos al intervenirlas.

### Otros enlaces de los canales

El [tutorial de Darcy/Transolver](https://hodgesj.substack.com/p/a-beginner-friendly-transolver-benchmark) sigue teniendo contenido y notebook bajo suscripción; la parte pública y los antecedentes de [Transolver](https://arxiv.org/html/2402.02366v2) y [PDEBench](https://arxiv.org/abs/2210.07182) quedan inventariados en las notas anteriores. El curso de Lambert y las noticias de hardware, robótica y alignment son materiales de contexto, no resultados académicos nuevos de George.

## Qué leer enseguida para el tema de agentes financieros

Orden de prioridad para construir la bibliografía anotada; estas son lecturas de contraste, no una lista exhaustiva de todo el syllabus:

| Fuente primaria | Qué aporta a la revisión |
|---|---|
| [τ-bench](https://arxiv.org/abs/2406.12045) y [FinToolBench](https://arxiv.org/abs/2603.08262) | Punto de partida para distinguir una respuesta convincente de una tarea completada y comparar criterios específicos del dominio financiero. |
| [AgentDojo](https://arxiv.org/abs/2406.13352) y [ToolEmu](https://arxiv.org/abs/2309.15817) | Dos maneras de ensayar fallos con herramientas simuladas. Separar prompt injection de información incompleta sin instrucciones maliciosas. |
| [AgentDoG](https://arxiv.org/abs/2601.18491) y [StepGuard](https://arxiv.org/abs/2608.24777) | Monitoreo y diagnóstico de trayectorias o pasos. Extraer qué información ve el guard y cómo se mide su costo de bloquear tareas benignas. |
| [Fabrication After Tool Failure](https://arxiv.org/abs/2609.14758) y [DRNOISE](https://arxiv.org/abs/2607.17291) | En el primero falta el dato usable; en el segundo se introduce una afirmación falsa. Contrastes directos con un resumen parcialmente útil cuyos enunciados son verdaderos. |
| [DTOC](https://arxiv.org/abs/2609.26121), [ContextRender](https://arxiv.org/abs/2609.37743) y [The Complexity Trap](https://arxiv.org/abs/2508.21433) | Líneas de compresión, retención y restauración de resultados. La contribución tendría que medir omisiones concretas por campo y sus efectos, no volver a proponer restauración genérica. |
| [Binding Drift](https://arxiv.org/abs/2607.18316), [Stale Does Not Mean Unsafe](https://arxiv.org/abs/2609.29522) y [Verification Portfolios](https://arxiv.org/abs/2609.10969) | Separan identidad, vigencia de datos y verificación con fuentes independientes. Evitan atribuir a nuestra idea lo que ya se probó en guardas y carreras de estado. |
