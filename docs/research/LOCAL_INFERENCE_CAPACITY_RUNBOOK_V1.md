# دليل السعة والجاهزية المحلية للفريق V1

2026-12-06. Full هو الافتراضي المؤهل سابقًا، وكل أوضاع الضغط/التأجيل غير المؤهلة تبقى
معطلة. NO-GO النهائي لضغط السياق ثابت؛ هذا الدليل لا يغير إعدادًا ولا يمنح إذن inference.
لم تشغّل خدمة Ollama أو حلقة CybORG أو Qwen ضمن إعداد هذا الدليل.

## الحد المحسوب، وليس حد كل تشغيل مستقبلي

أعلى Worker في مجموعة الـ36 المعاد بناؤها: **7457 input +512 output +1024 safety
=8993**. حد أدنى محسوب لهذا المدخل فقط، لا نافذة شاملة لكل خطوات المهمة أو repair.
أعلى Coordinator في المجموعة: 3125 +1536 =4661.

تدقيق المجموعة التاريخية الأوسع الموجودة أصلًا، 81 تمثيل طلب/لقطة، كشف:

- Worker: 73 حالة، peak **9578 input /11114 required**، من frame معاد بنائه؛ ليست
  generation جديدة أو HTTP تاريخية مثبتة. عدّ السعة لا يثبت صلاحيات أي مرشح ظل.
- Coordinator: 8 حالات، peak 3125/4661 كما سبق.
- 33 prompt counts تاريخية طابقت العد: 25 Worker بحد مقاس 6632، و8 Coordinator
  بحد 3125. الأعداد الأصغر المثبتة بالرد لا تلغي المدخل الأكبر المعاد بناؤه.
- لا format_repair حقيقي داخل هذا corpus. حالة repair الموجودة في اختبار الوحدة تعطي
  2187 input /3723 required، لكنها **modeled** ولا تحد حجم repair حقيقي.

الحجم الأقصى المستقبلي، أو لأخطاء validation/repair غير المسجلة: **UNKNOWN**.
قد يضيف Cognition توجيهًا أو repair إلى view، بينما frames ليست كل تفاصيل طلب HTTP.
لذلك لا يتخذ أي peak تاريخي تصريحًا مسبقًا لكل الطلبات.

| السعة | هامش فوق 8993 | هامش فوق 11114 | الحكم الحسابي ونطاق التأهيل |
|---|---:|---:|---|
| 4096 | -4897 | -7018 | لا يتسع لأي من الـpeaks؛ neutral 4K لا يؤهل cyber Full |
| 8192 | -801 | -2922 | لا يتسع |
| 10240 | 1247 | -874 | يغطي peak المجموعة الثابتة فقط؛ غير مؤهل للإنتاج |
| 12288 | 3295 | 1174 | مرشح تأهيل حسابي للمجموعة المعروفة؛ غير مؤهل live |
| 24576 | 15583 | 13462 | له دليل technical live bounded سابق، وليس ضمان مهمة كاملة |

12288 مرشح للمراجعة من زاوية السعة فقط. عداد الإنتاج المثبّت يقبل request shape ذات
num_ctx=24576 وtemperature=0 وnum_predict=512 وthink:false وtruncate:false وshift:false.
تغيير num_ctx إلى12288 داخل ملف الطلب لا يؤهله: العداد يرفض الشكل غير المدعوم قبل HTTP.
يوجد development counter منفصل لحالة 4096 المحايدة؛ لا يحوّل بقية القيم أو المسار السيبراني
إلى أوضاع مؤهلة. لا تنزيل أو تبديل نموذج/عداد أو رفع تلقائي للسعة.

## فحص السعة قبل الإرسال

في providers.Cognition.complete: تحقق byte limit، ثم عد الطلب الكامل المثبّت متى كان
model/context في نطاقه، ثم required=input+max_output_tokens+1024، ثم context/team budget
قبل before_dispatch وHTTP. تعذّر العد أو تجاوز النافذة يسجل dispatched:false ويرفض الطلب.
truncate:false وshift:false قائمتان عند تهيئة ollama_num_ctx؛ لا حذف أدلة أو truncation.
النموذج/الإعداد خارج النطاق قد يستخدم مسار bytes القديم المسمى صراحة، وليس عدّ tokens
دقيقًا. لا تستخدمه للتحايل على فشل عدّ Qwen المثبّت.

worker لديه إصلاح صيغة واحد قائم أصلًا عند JSON/Pydantic failure. ليس مخفيًا: request
مستقل، يعاد عدّه ويُسجل ويُحاسب، ويخضع لنفس حدود المزود ولحد الطلبات عند تشغيل harness
محدود. لا retries للمهلة ولا fallback generation جديدة. يجب احتساب Coordinator وأي
repair ضمن الميزانية؛ لا تخفض unknown reserved usage أو تحسب safety رموزًا مستهلكة.

## خطوات عمر، دون أدلة خاصة أو inference

من source checkout كامل، Python>=3.12 وبيئة المشروع ذات dev dependencies:

```powershell
python -m pip install -e ".[dev]"
python -B -m pytest tests/research/test_prefix_capacity_audit.py tests/research/test_context_token_breakdown.py tests/test_context_management.py tests/test_provider_accounting.py -q -p no:cacheprovider
python -B -m tests.research.context_experiments.prefix_capacity_audit --input-tokens 7457 --capacity 12288
```

الأمر الأخير **حساب فقط** من العدد المعطى؛ لا يعيد التحقق من tokenizer ولا ينشئ خطة أو
طلبًا للنموذج. المتوقع required=8993 وPASS_CALCULATED_ONLY وtoken_count_origin=
supplied_not_recounted. اختبر 9578 أو8192 لفهم الحد الأوسع/الفشل، دون تعديل أي إعداد.

لعد طلب Full محلي مأذون محفوظ كـJSON request أو transcript record، مع أصول Windows
AMD64 المطابقة مسبقًا، دون الحاجة لخدمة Ollama:

```powershell
python -B -m tests.research.context_experiments.prefix_capacity_audit --request-file .local/my-full-request.json --capacity 12288
```

يبقى source request عند profile المثبّت24576؛ --capacity للمقارنة الحسابية فقط ولا يعيد
كتابته. لا تنشر الملف. فقد الأصول/الشكل غير المدعوم/النافذة المتجاوزة => BLOCKED؛ لا
تصنع count من bytes. هذان الأمران لا يثبتان استعداد الجهاز أو أهلية الحالة للتنفيذ.

## فحص الجاهزية الموجود — اختياري، يحتاج خدمة قائمة، لا يبدأها

الأمر التالي **للفريق لاحقًا فقط**؛ لم يُنفّذ في مهمة التوثيق، ولا يولد ردًا أو يبدأ episode:

```powershell
python -B -c "import json; from tests.research.context_experiments.working_context_runner import runtime_preflight; print(json.dumps(runtime_preflight(), indent=2))"
```

يعيد استخدام فحوص RAM/disk والأصول والخدمة والعملية القائمة والتنافس والاتصالات.
يتطلب Ollama0.40.16 وqwen3.5:4b ببصمته، GGUF/tokenizer/libllama/renderer المطابقة
لثوابت backend.app.token_counting؛ اسم النموذج وحده لا يكفي. لا يعدّل الإعدادات ولا
يشغّل service أو unload. إن كانت الخدمة غير موجودة فهذه عقبة، لا تُشغّل تلقائيًا.
وجود نموذج مقيم لا يثبت أنه مشغول أو خامل؛ هذا الفحص المتحفظ يوقفه للمراجعة اليدوية.
قراءة ps أو metadata لا تؤهل setting جديدًا أو تثبت عدم ظهور عميل آخر بعد الفحص.

## RAM وVRAM والقرص والتزامن

الاختبارات التقنية السابقة كانت CPU-only Windows بحوالي16 GiB RAM. شرط >=5 GiB
متاحة و>=2 GiB disk هو **سياسة preflight لذلك البايلوت**، لا حد عتاد عالمي لـQwen.
لا تتوفر هنا قراءة عن جهاز عمر، أو VRAM متاحة لديه، أو قياس تحميله الفعلي: **UNKNOWN**.
GPU لم يستخدم في التأهيل السابق؛ تأهيل GPU مختلف يحتاج هوية runtime وتحميلًا ومراقبة
مناسبين منفصلين. نجاح حساب السعة لا يثبت أن RAM أوVRAM تكفي.

استهلاك الذاكرة قد يزيد مع context وparallel inference والطلبات المقيمة. لا نعطي رقم
ذاكرة مضمونًا من عدد tokens وحده، ولا نستنتج الذاكرة الحرة من RAM الإجمالية. افحص موارد
الجهاز الحالي والتنافس والـresident models والاتصالات وإعداد النافذة؛ حافظ على inference
حصرية للبايلوت المقيد. لا تغير parallelism أوkeep_alive أوpower plan لتجاوز فشل الفحص.
إذا نقصت الموارد، يتوقف التشغيل ويحرر المستخدم موارده يدويًا أو يُحال إلى عتاد مؤهل؛
لا إغلاق تطبيقات تلقائي، ولا نموذج آخر، ولا حذف أدلة، ولا إسقاط قيود admission.

## الإشراف والفشل والتجارب العلمية

المشرف القائم Windows Job Object يحتوي العمليات التابعة المملوكة، وله كشف suspension
وإيصال SUSPENDED_OR_INTERRUPTED. خدمة Ollama الخارجية ليست ضمن job. keep-awake
مؤقت opt-in بإذن منفصل، وليس تغيير power plan أو ضمانًا ضد نوم المستخدم/إغلاق الغطاء.
900 ثانية best-effort للبايلوت السابق، 880 execution ثم cleanup/evidence؛ ليست مهلة OS
صارمة. نموذج بطيء أو انقطاع/تعليق لا يصبح إجابة خاطئة أو نجاحًا بعد زيادة حدود تلقائية.

لا يوجد في Swarm CLI وضع --preflight-only؛ preview بلا --execute آمن لكنه ليس فحص جاهزية
كاملًا. لا تقترح أمر execute كأنه readiness check؛ preflight الخاص به يتوقع research-workbench
ومحرك CC4 مثبتًا، ولا يبدل فرع review تلقائيًا. لا أمر episode حي في هذا الدليل.

قبل أي عمليات تقييم نهائية: عقود/فرع/بصمات موحدة، Study/splits/world witnesses/pairing
مراجعة ومعتمدة، صلاحيات أدلة ثابتة، ميزانيات متساوية تشمل المنسّق والإصلاحات، محاسبة
معلومة/مجهولة، إشراف وإلغاء وcleanup مختبرة على العتاد المستهدف، وإذن تشغيل صريح.
التأهيل التقني السابق وPASS الحسابي لا يثبتان اكتمال ذلك أو mission success أو أفضلية علمية.

مصدر الأرقام التفصيلي المحلي: .local/context-closure-20261206/capacity-audit.json
وcapacity-provenance.json؛ لا تضم الطلبات أو الأوزان أو الـtranscripts إلى Git.

تحقق الإغلاق: **796 passed، صفر failed، و37 deselected** في الانحدار العام المحدود.
تشمل الاستبعادات فحوص التاريخ/العداد المحلي الاختيارية ونتيجة خاصة؛ لم تشغّل engine
episodes أو inference. نجحت فحوص preview والحساب أعلاه، وفحص روابط Markdown، وحفظ
بصمات الأدلة والمطالبات والعقود وFull. هذه ليست قراءة جاهزية خدمة أو عتاد عمر.
