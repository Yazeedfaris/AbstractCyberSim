# Safe Context Efficiency — مراجعة دمج محدودة V1

تاريخ المراجعة: 2026-12-05. هذا increment اختبارات وتسليم، لا roadmap جديدًا.
**القرار: لم يثبت مبرر آمن لتفعيل تمثيل مختلف في قرارات الوكلاء.**
بقي Full كما هو؛ لم يتغير أي ملف runtime أو prompt أو schema أو policy.

## نقاط الدمج الفعلية

1. Run يبني العرض الخاص من الذاكرة والملاحظات والرسائل التي وصلتها صلاحية
   التسليم، ويمرره إلى Cognition. `context_tick` يضبط وقت الرصد خارج الطلب.
2. `Cognition.worker` يضيف `suggested_action`؛ وcoordinator يستقبل
   `delivered_reports`. يطبق complete إسقاط candidate defaults القابل للاستعادة
   الموجود أصلًا؛ لم يتغير هذا الإسقاط أو معنى المرشحين في هذه المراجعة.
3. complete يستخدم JSON compact كاملًا، prompt الدور الحالي، schema الأصلية،
   think:false وحدود output/context/team. عند نطاق العداد المثبت يعد الطلب
   قبل الإرسال؛ ولا يصل طلب مرفوض للسعة أو الميزانية إلى HTTP.
4. `ABSTRACTCYBERSIM_CONTEXT_MODE` غير معين أو full هو الافتراضي. observe
   يسجل sidecar **بعد محاولة dispatch** دون تغيير الطلب أو إعادة عده inline.
   الاستخدام الحقيقي/المجهول وحجوزات الميزانية وتكلفة Coordinator وrepair
   تبقى منفصلة. فشل الرصد الاختياري لا يستبدل قرار المزود؛ وهذه هي fallback
   التشخيصية الموجودة أصلًا، وليست fallback إلى نموذج أو استراتيجية أخرى.
5. `experimental_compact` مرفوض. interned_v1 وneed_context ليست أوضاعًا
   إنتاجية صالحة أيضًا. لا تفعيل تلقائي للاسترجاع ولا تبديل تمثيل عند overflow.

## ما قيس من السياقات التاريخية

قورنت 43 request record تاريخية من الـ85 سياقًا المعروف، مع استبعاد 42 frame
حتى لا تعد snapshots كطلبات جديدة. وفق دفتر الاستخدام التاريخي، هذه السجلات
تضم 42 محاولة HTTP وسجلًا واحدًا مرفوضًا قبل الإرسال. طابق العد offline
**37/37** قيمة `prompt_eval_count` فعلية متاحة؛ القيم الست الأخرى offline
وليست استعمالًا فعليًا مقاسًا. لم يُرسل أي طلب إلى /api/chat في هذه المراجعة.

المقارنة هي الطلب التاريخي نفسه مقابل archive افتراضي تحت **نفس prompt
الإنتاجي الأصلي**؛ لم تُضف تعليمات لفك المراجع، ولم يُنفذ البديل. استُخدم
vocabulary/renderer/model/DLL المثبت، دون tensors أو generation. تبقى الأعداد
مشروطة بنطاق العداد، ولا تؤهل السلوك الدلالي للبديل.

| الدور | سجلات | input الأصلي | input الافتراضي | الفرق |
|---|---:|---:|---:|---:|
| Worker | 35 | 122253 | 124473 | زيادة 2220 |
| Coordinator | 8 | 21706 | 16222 | انخفاض 5484 |
| المجموع | 43 | 143959 | 140695 | انخفاض 3264، نحو 2.27% |

انخفض الإدخال في 10 سجلات وازداد في 33؛ التوفير الافتراضي يتراوح من **-132
إلى +708** للطلب. ليست المقارنة episode جديدة أو إجماليًا لاستعمال نموذج؛
output البديل وlatency وجودته مجهولة. **التوفير الفعلي في pipeline = صفر**.

مثال التكرار الحقيقي في مدخل Coordinator: نسخ catalog وcandidates وknown،
أو proposals متطابقة في مواضع سجل مختلفة. لكن sessions متساوية بالبايت داخل
تقريري Red_0 وRed_1 لا تعني ملكية مشتركة؛ `session=0` مرتبط بكل عامل على حدة.
تظل أغلفة sender/recipient/evidence/times مختلفة. لا نحذفها أو ندمج ملاحظات
تختلف في المصدر أو الوقت أو ownership، حتى إن اتفق وصفها النصي.

نجحت إعادة البناء الحرفي للرسالة الأصلية في **43/43**. مع ذلك، صنّف مدقق V2
44 قسمًا في 6 من سجلات الطلبات هذه بأنها غير محسومة provenance. هذا subset
من corpus الـ85؛ لا يعيد تصنيف الأقسام التسعين المحجوبة سابقًا كأنها مصرح بها.
pack/restore يثبتان الحفظ البنيوي ولا يصدران تصريحًا جديدًا للوصول أو النقل.

## العائق الدقيق أمام تفعيل interning

- neutral test الناجح يشرح `payload.references` و`interned_v1` صراحة، ويطلب
  FinalAnswer. prompts العامل والمنسّق الإنتاجية لا تشرح هذا الترميز وتطلب
  ActionProposal أو assignments. تأهيل ذلك الاختبار ليس تأهيلًا لهذا العقد.
- الإشارة من تقرير عامل إلى sessions في تقرير عامل آخر، رغم الاستعادة الدقيقة،
  لم تتأهل لفهم النموذج وحدود ownership. لا يثبت انخفاض input عدم تدهور القرار.
- provenance غير المحسومة لا يجوز منحها صلاحية بناء على وجود نسخة أو message.
- مكسب Coordinator وحده لا يبرر تطبيق التمثيل على كل الأدوار؛ Worker هنا يزداد.

لذلك **لم تُضف feature flag لتمثيل غير مؤهل، ولم يتغير fallback أو admission**.
المتاح الآمن الحقيقي هو Full مع observe الاختياري الموجود. أي تفعيل لاحق
يحتاج عقد تمثيل versioned مستقلًا، وحقوقًا متحققة، واختبار جودة محدودًا منفصل
التفويض على prompts وأدوار تمثل المسار المقصود. لا ننفذ ذلك بهذه المهمة ولا
نقدم انخفاض البايت أو الاستعادة البرمجية كبديل عن هذا الدليل.

## ما أضيف في الكود

توسعة `tests/test_context_management.py` فقط؛ لا تعديل runtime:

- منع اختيار interned_v1/experimental_compact/need_context قبل العداد أو HTTP.
- مقارنة Full/observe في Cognition الحقيقي لكلا الدورين، مع HTTP وعداد وهميين:
  نجاح، byte limit، team budget، context limit وفشل هوية العداد. الطلب والقرار
  والميزانية والـtranscript نفسه؛ لا dispatch عند الرفض ولا محاسبة كاذبة.
- حفظ فصل ownership عندما تتطابق قوائم session بالقيمة تحت عاملين مختلفين.
- تثبيت الفصل بين عقد التوافق المحايد والـprompts وActionProposal الإنتاجية.

يبقى اختبار AST المرجعي مثبتًا أن أجسام وظائف المسار المؤهل لم تتغير، عدا hooks
الرصد القديمة المسموح بها. لا أفعال أو native engine أو inference في هذه الاختبارات.

نتائج هذه المراجعة: **430 passed، صفر فشل، 36 deselected** في الاختيار الواسع
للسياق والمزود والعقود. المستبعدات هي فحوص العد التاريخي الاختيارية؛ العد المباشر
الموصوف أعلاه تحقق منفصلًا دون inference. الاختيار المركّز أعاد 78 passed،
وأمر الفريق العام أدناه أعاد **56 passed** مع منع الأدلة الخاصة وصفر محاولات
قراءتها. الأعداد متداخلة ولا تُجمع. نجح smoke Full/observe وتقرير الاستخدام
والـpreview. لم تُشغّل scientific episodes أو native engine suites.

## ما يستطيع عمر إعادة إنتاجه دون أدلة خاصة

المتطلبات: Python >=3.12 واعتمادات المشروع وpytest من `pyproject.toml`.
من جذر المستودع وببيئة Python المحلية:

```powershell
python -B -m pytest tests/test_context_management.py tests/test_provider_accounting.py tests/test_contracts_and_transport.py tests/research/test_ollama_context_policy.py -m "not engine" -q -p no:cacheprovider
python -B -m tools.context_management_smoke --mode full --output .local/omar-review-full-01
python -B -m tools.context_management_smoke --mode observe --output .local/omar-review-observe-01
python -B -m tools.context_usage_report --transcript .local/omar-review-observe-01/provider-transcripts.jsonl
python -B -m tests.research.context_experiments.local_qwen_compatibility
```

اختر مجلدات output جديدة. الـsmoke موسوم MOCK_ONLY_NO_MODEL_OR_ENGINE،
نفس request hash وSleep في Full/observe، وactual_model_calls=0. التقرير يعرض
64 input و16 output **وهمية**، ولا يحول حجوزات إلى استعمال. preview يظل full
وlive_authorized:false. لا تتطلب هذه الأوامر Ollama أو CC4 أو .local الخاصة.

قياس neutral أكبر دون inference متاح أصلًا بالأمر التالي، بشرط وجود أصول
العداد المطابقة على Windows AMD64. ليس جزءًا لازمًا لاختبارات الفريق العامة:

```powershell
python -B -m tests.research.context_experiments.efficiency --public-scaling --output .local/omar-review-scaling-01.json
```

أما الأعداد التاريخية أعلاه فتحتاج corpus الخاص المثبت؛ لا نوزع مدخلات
الوكلاء أو transcripts لإعادة إنتاجها. المثال العام المتوسط يعيد 2042/1551
input، والاختبار الحي السابق حقق 2181/1740 total مع نجاح الجوابين؛ هذه النتيجة
تبقى مقصورة على الحالة المحايدة. لا inference تلقائي أو تفويض حي في هذا الدليل.

لتفعيل الرصد فقط قبل إنشاء Cognition في جلسة backend مصرح بها:

```powershell
$env:ABSTRACTCYBERSIM_CONTEXT_MODE = "observe"
```

للرجوع إلى Full عند إنشاء Cognition لاحقًا:

```powershell
$env:ABSTRACTCYBERSIM_CONTEXT_MODE = "full"
```

لا تغيّر الراية prompt أو model أو context limit. الـsidecar لا يغطي حالات
الرفض قبل dispatch؛ تفاصيلها تبقى في المسار الأصلي. لم نوسع هذا السلوك.

## استراتيجية Draft PR

PR #3 قاعدة `EviLooo:research-workbench` ورأس `Yazeedfaris:research-workbench`
عند ade459d؛ لا يُعدّل أو يُدمج هنا. نشر Context V2 موجود على فرع fork
`experiment/context-builder-v2` عند e0c8912 قبل هذا increment.

للمراجعة الضيقة: base في **الـfork نفسه** = experiment/context-builder-v2،
head = review/context-full-guardrails، المشتق من e0c8912. الفرق المقصود commit
واحد بملفي هذا المستند وtest_context_management.py فقط. لا نفتح PR تلقائيًا.
PR مباشر إلى فرع الفريق سيضم أيضًا عمل PR #3 والسياق السابق، فلا نقدمه كـincrement
صغير. أي دمج إنتاجي لاحق يبقى منفصلًا وقابلًا للمراجعة بعد قرار الفريق.
