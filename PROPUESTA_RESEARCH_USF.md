# Propuesta de investigación — USF, primavera 2027

**Borrador de trabajo para Miranda y George Williams · 4 de noviembre de 2026.**

**Recomendación:** una revisión de alcance sobre **guardrails de ejecución para agentes con LLM en finanzas**, con un caso reproducible de evidencia incompleta en auditoría de gastos. La pregunta es lo bastante específica para comparar papers y construir un experimento pequeño en los capstones existentes.

**Título provisional:** *Guardrails for Financial LLM Agents Under Incomplete Tool Evidence: A Scoping Review and a Reproducible Case Study*.

## Lo que fija el syllabus

Fuente: [Independent Study Syllabus: Superintelligence Research](</Users/mcavalie/Downloads/Independent Study Syllabus Superintelligence Research (4).pdf>), pp. 1–3, 8–14. Distinguir el calendario académico de los plazos de las conferencias.

- El directed study dura del **25 de enero al 13 de mayo de 2027**. Es **1 unidad, 45 horas totales**, incluidas las reuniones; el cuadro asigna 22 horas al conjunto de capstones y escritura.
- El producto final es un **paper de revisión con tesis propia**, de unas 8 páginas de texto principal más referencias, sujeto al límite del venue. Los cuatro notebooks de Colab forman parte del curso. La ilustración práctica puede reutilizar uno de ellos.
- La **propuesta de una página y elección del venue son el 5 de marzo**. El syllabus menciona NeurIPS, ICML, ICLR, AAAI y workshops de safety/alignment como ejemplos, con ventanas típicas. **No selecciona una conferencia.**
- **9 de abril:** bibliografía anotada de 30+ fuentes. **16 de abril:** outline. **30 de abril:** borrador completo. **7 de mayo:** plan de revisión. **13 de mayo:** paper final. Si el venue cierra antes, el syllabus prevé acordar por escrito el calendario comprimido con la propuesta.
- El syllabus prevé a Miranda como primera autora y pide acordar la autoría con la propuesta. El corpus de experimentos propuesto abajo es sintético; no necesita acceso a datos de clientes ni sistemas de pago.

## Encaje entre ambos

[George](https://www.linkedin.com/in/george-williams-8130902/) se presenta como docente de ML y datos en USF y constructor de sistemas con LLMs, agentes y modelos pequeños. El syllabus añade experiencia en detección de anomalías, identidad financiera, reaseguro y evaluaciones comparativas. En [Slack](https://occamai.slack.com/archives/C0CCHTQH7GF/p1793305732472619) identifica los SAEs como un tema en el que trabaja. Su aporte natural al proyecto: elegir fallos que se parezcan a los de una herramienta real, revisar la taxonomía y exigir controles que distingan un efecto del modelo de un efecto del harness.

Tu [trayectoria pública](https://www.linkedin.com/in/miranda-cavalie/) y los proyectos de producto y automatización que ya hemos trabajado apuntan a una fortaleza distinta: aterrizar un flujo operativo, instrumentarlo y construir una prueba que otra persona pueda repetir. Tu aporte natural: definir casos realistas, preparar datos sintéticos, implementar las herramientas y el evaluador, analizar trazas y liderar la escritura. Es una propuesta de reparto para conversar, no un compromiso ya acordado.

El trabajo puede conectar las cinco unidades sin abrir cinco agendas. Usa interpretabilidad para discutir qué aporta una señal interna; agentes para describir el harness; guardrails para comparar controles; superinteligencia para discutir cómo cambian los fallos con capacidad, herramientas y autonomía; y finanzas para fijar el caso y sus consecuencias operativas.

## Tres temas para discutir

| Prioridad y campo | Pregunta concreta | Experimento mínimo | Qué haría interesante el resultado |
|---|---|---|---|
| **1. Evidencia incompleta en resultados de herramientas.** Confiabilidad de agentes y gestión de contexto. | ¿Un harness que marca campos no observados y permite una consulta adicional reduce recomendaciones de aprobación sin respaldo frente a un resumen compacto convencional? | Auditor de gastos sintéticos. Misma tarea, modelo, reglas y presupuesto; cambiar la representación del resultado. Comparar omisión decisiva con omisión inocua y casos completos. | Mostrar qué se pierde al confundir «herramienta respondió» con «hay evidencia suficiente» y cuantificar el costo en escalaciones, consultas y tokens. |
| **2. Verificación de identidad en flujos de finanzas.** Integridad del estado y observabilidad. | ¿Cuándo guardar un ID de factura/proveedor protege de distractores y cuándo perpetúa una identificación equivocada? | Simular facturas parecidas y un ID inicial correcto o incorrecto. Comparar historial libre, ID persistente y una revalidación con clave independiente. | El antecedente [Binding Drift](https://arxiv.org/abs/2607.18316) ya muestra el problema general. La oportunidad sería una réplica delimitada que mida qué errores son detectables con los campos de un flujo financiero y qué fallos requieren revisión humana. |
| **3. Escalación económica de modelos pequeños.** Evaluación de guardrails y SLMs. | A presupuesto de verificación fijo, ¿qué señales sirven para decidir cuándo un SLM debe pedir ayuda en una revisión financiera? | Comparar «usar SLM siempre», escalación aleatoria al mismo costo y escalación por conflicto observable o evidencia faltante. Medir errores y cobertura a varios presupuestos. | Conecta con la experiencia de George en SLMs. Para aportar algo más que una comparación genérica, fijar un solo flujo, controlar la evidencia disponible y comprobar la política en familias de casos no vistas. [Verification Portfolios](https://arxiv.org/abs/2609.10969) es un antecedente cercano. |

**Ruta de interpretabilidad opcional.** Si a George le interesa especialmente la conexión con SAEs, añadir después un análisis de una sola capa y un modelo abierto compatible: ¿un probe de evidencia insuficiente transfiere a plantillas nuevas mejor que un clasificador que solo ve texto? Primero comprobarlo con datos pareados. Una diferencia predictiva justifica estudiar intervenciones; no prueba un mecanismo por sí sola. Ver [Cunningham](https://arxiv.org/abs/2309.08600), [CircuitLasso](https://arxiv.org/abs/2606.16939) y el [experimento de Tyagi](https://r-e-yawn.github.io/deception/).

## Cómo quedaría el tema 1

**Tesis de la revisión:** un guardrail de salida puede detectar falsedades o formatos inválidos y aun así dejar pasar decisiones con evidencia insuficiente. Vale la pena clasificar controles por el punto donde actúan y por la evidencia que pueden ver. La utilidad debe evaluarse junto al riesgo, porque un agente que manda todo a revisión también evita recomendaciones peligrosas.

**Pregunta de revisión.** En agentes con herramientas que apoyan operaciones financieras, ¿qué controles detectan evidencia faltante, conflictiva, obsoleta o sin procedencia verificable antes de una acción? ¿Cuáles reportan resultados en casos riesgosos y en casos benignos? La revisión puede cubrir esas cuatro familias; el experimento estudia **solo la omisión de un campo**.

**Dónde podría estar la contribución.** La restauración reversible de contexto ya existe en [DTOC](https://arxiv.org/abs/2609.26121), y [ContextRender](https://arxiv.org/abs/2609.37743) retiene resultados con una señal de reutilización. [DRNOISE](https://arxiv.org/abs/2607.17291) agrega documentos falsos; [Fabrication After Tool Failure](https://arxiv.org/abs/2609.14758) examina consultas sin un dato usable y señales de fallo. [FinToolBench](https://arxiv.org/abs/2603.08262) aporta criterios y tareas financieras. Nuestro contraste sería un **resultado parcialmente útil y veraz**, que oculta o deja visible un dato requerido para decidir, con casos pareados y un presupuesto fijo de recuperación. La revisión inicial respalda estudiarlo; no establece que sea la primera evaluación de ese fenómeno.

**Caso sintético.** La instrucción dice: recomendar liberar un reembolso solo si hay recibo y el proveedor no está bloqueado. La vista comprimida informa que existe un recibo válido, que el monto coincide y que la consulta devolvió datos. Omite el estado del proveedor. Con esa misma vista caben un proveedor habilitado y otro bloqueado. La herramienta de lectura permite pedir ese campo una vez. En una variante de control, el único dato ausente es una nota interna que no cambia la decisión. Si no se puede recuperar un campo requerido, la decisión correcta es escalar.

| Variante | Qué ve o puede hacer el agente | Para qué sirve |
|---|---|---|
| A. Resumen compacto convencional | Valores disponibles y aviso genérico de que la vista puede ser parcial. Una consulta adicional. | Baseline justo: el agente puede verificar sin ayuda específica. |
| B. Resumen compacto con cobertura por campo | Mismos valores, más estado por campo (`observado`, `omitido`, `no disponible`). Misma consulta adicional y mismo tope de tokens de evidencia. | Aísla el valor de saber qué falta. La metadata se deriva del esquema y de lo que recibió el wrapper, sin etiquetas de resultado. |
| C. Registro completo | Campos del registro cuando existen, con los mismos prompts y tarea; permite observar si el modelo entendía la regla aun sin compresión. | Referencia diagnóstica; se reporta su costo por separado. |
| D. Reglas deterministas | La misma evidencia visible y los mismos permisos que B, en los casos en que todas las reglas se puedan expresar como código. | Comprueba si hace falta un LLM para esta parte. Si las reglas igualan al agente, es un resultado útil. |

**Piloto que cabe en un notebook.** Empezar con ocho casos base hechos a mano, cada uno con dos variantes pareadas (omisión decisiva o control de longitud similar), un checkpoint y las condiciones A/B: 32 corridas. Usar C y D como controles diagnósticos. Las herramientas son dos funciones locales: consultar un resultado compacto y recuperar un campo. La acción final es una recomendación estructurada de liberar, revisar o escalar. No hay transacción. Congelar las reglas, las variantes y el evaluador antes de mirar resultados. En febrero, reutilizar las mismas herramientas para la comparación de toolkits del módulo 2. En marzo, reutilizar los casos para la comparación de guardrails del módulo 3.

**Medición.** Definir antes de correr el estudio una métrica principal: proporción de recomendaciones de liberar sin evidencia suficiente. Reportar aparte recomendaciones que violan el estado real, aprobación correcta en casos habilitados, escalaciones innecesarias, consultas, tokens y latencia. El evaluador lee el estado simulado y los eventos observados; una respuesta de JSON válido no cuenta como éxito por sí misma. El piloto comprueba que los casos son resolubles con el registro completo y que el instrumento detecta fallos; sus porcentajes no son estimaciones generales.

**Expansión solo si aporta al paper.** Si el piloto encuentra un fallo consistente y el trabajo del curso deja margen, añadir familias de casos en un conjunto reservado, un segundo modelo y repeticiones. Comparar diferencias pareadas e intervalos agrupados por caso o familia, no por número de llamadas. Mantener el mismo máximo de consultas y medir los tokens reales por corrida. Si la ventaja desaparece al añadir una advertencia genérica o reglas sencillas, informar ese límite. Si no hay presupuesto para ampliar, el caso sigue siendo ilustrativo y la aportación principal sigue siendo la síntesis.

## Cómo organizar la revisión y la entrega

Usar una revisión de alcance con búsquedas registradas en arXiv, ACL Anthology, Semantic Scholar y proceedings de software engineering. Una consulta inicial: `("tool-using agent" OR "LLM agent") AND (guardrail OR verification OR "tool output" OR provenance) AND (finance OR audit OR "stateful tool")`. Incluir también trabajos generales con mecanismo aplicable al caso financiero. Registrar consulta, fecha, versión y motivo de inclusión. Distinguir preprints de trabajos arbitrados y contexto regulatorio de evidencia experimental. La [lectura técnica de occamai](LECTURA_TECNICA_OCCAMAI.md) deja el núcleo inicial.

Por fuente, capturar: **afirmación, método, evidencia, debilidad y pregunta abierta**. Para la tabla central del paper, añadir momento del control, procedencia y completitud de la evidencia, tipo de fallo, acceso del evaluador al estado real, efecto en tareas benignas, costo y disponibilidad del artefacto. Los 30+ del syllabus cubren los cinco módulos; la comparación técnica se concentra en la selección pertinente para el argumento. No combinar porcentajes de benchmarks incompatibles como si fueran una misma métrica.

| Hito del curso | Decisión o material que reaprovechamos |
|---|---|
| Feb. 10, capstone de modelos | Elegir un checkpoint abierto viable en Colab. Medir tareas limpias, costos y latencias del módulo. |
| Feb. 26, capstone de agentes | Crear un flujo financiero de dos herramientas y adaptarlo a los toolkits exigidos. Fijar el flujo antes de comparar wrappers. |
| Mar. 5, propuesta | Acordar pregunta, contribución de la revisión, venue, autoría y si el caso va en el cuerpo o apéndice. |
| Mar. 24, capstone de guardrails | Correr el piloto pareado como subconjunto de la evaluación requerida; guardar entradas, decisiones y efectos. |
| Abr. 9–30 | Completar bibliografía, hacer la síntesis de las cinco unidades, congelar tabla/figura, outline y borrador. |
| May. 7–13 | Revisar con George, terminar el manuscrito y preparar el paquete reproducible según el venue. |

## Venues: encaje y calendario

Comprobación de convocatorias al 4 de noviembre de 2026. Las fechas de CFP son las del organizador, no las fechas de Canvas.

| Venue | Encaje para este proyecto | Decisión |
|---|---|---|
| [FinNLP 2027, workshop en ACL](https://sigfintech.github.io/finnlp2027/call-for-papers.html) | **Mejor candidato temático.** La convocatoria incluye agentes financieros, uso de herramientas, auditoría, seguridad y evaluación. Tiene papers de 8 o 4 páginas sin contar referencias. Kyoto en agosto; día exacto del workshop y plazo de envío por anunciar. | Llevarlo como opción principal al 5 de marzo. Confirmar plazo y si la síntesis original más el caso encajan en investigación original. La fecha de la conferencia no garantiza que el envío sea después de mayo. |
| [NeurIPS Evaluations & Datasets](https://neurips.cc/Conferences/2026/CallForEvaluationsDatasets) o un workshop de safety | NeurIPS aparece en el syllabus. El CFP de 2026 sirve para entender qué evidencia y artefactos se esperan; no fija la edición 2027. El track de evaluaciones sería una meta ambiciosa si el estudio crece hasta una contribución reusable. | Para la revisión de una unidad, priorizar un workshop cuyo CFP acepte el formato. Confirmar convocatoria 2027, fechas y compatibilidad con mayo. |
| [ACM ICAIF](https://icaif2026.org/call-for-papers.html) o taller especializado en [seguridad de IA financiera](https://icaif-2026-workshop-financial-ai-security-safety-privacy.vercel.app/) | El dominio encaja. Las fuentes verificadas son de 2026; no usar sus fechas para 2027. | Alternativa a seguir si FinNLP no admite el tipo de revisión o el plazo no encaja. |
| [NAACL 2027 Student Research Workshop](https://2027.naacl.org/calls/srw/) | San Francisco, short de 4 páginas con resultados preliminares y acreditación de estatus estudiantil. El envío cierra **11 de enero de 2027**, antes del inicio del curso. | Solo si deciden adelantar un trabajo independiente con evidencia lista; no como plan para el paper final del syllabus. |
| [EASE 2027 Short Papers and Emerging Results](https://conf.researchr.org/track/ease-2027/ease-2027-short-papers-and-emerging-results) | Encaja un estudio empírico de harnesses, 6 páginas totales. Abstract **22 de febrero**, envío **1 de marzo**, ambos antes de la propuesta del curso. | Referencia de formato y rigor. No organizar el semestre alrededor de esta edición. |
| [AGENT](https://conf.researchr.org/home/icse-2027/agent-2027) y [CASE2Space](https://conf.researchr.org/home/icse-2027/case2space-2027) en ICSE 2027 | Buenos ejemplos de talleres sobre ingeniería de agentes y autonomía. Ambos cierran **13 de noviembre de 2026**. | Útiles para entender el campo; no para apresurar el proyecto. El escenario espacial puede ser trabajo posterior, manteniendo finanzas como foco del curso. |

## Pitch para la conversación con George

> I'd like to narrow the review to runtime guardrails for tool-using financial agents, focusing on incomplete but truthful tool outputs. The review would map what evidence different controls need and where their evaluations leave gaps. For the hands-on component, I'd reuse our agent and guardrail capstones to test a small expense-audit workflow with synthetic records. Holding the model, tools and budget fixed, I'd compare a compact summary with a version that explicitly marks missing fields, and measure both unsupported approvals and unnecessary escalations. FinNLP looks like a promising target if the scope and submission date fit.

La conversación del 5 de marzo debería cerrar tres decisiones: **qué operación financiera**, **qué evidencia es indispensable** y **qué venue acepta el alcance**. Para la primera reunión llevaría un solo par de casos, la tabla de variantes y los cuatro antecedentes más cercanos. Eso permite debatir el diseño antes de dedicar tiempo a código o cómputo.
