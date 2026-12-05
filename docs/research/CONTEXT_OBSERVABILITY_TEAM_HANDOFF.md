# تسليم رصد السياق والمحاسبة — Context Management V1

هذه إضافة رصد اختيارية للمسار المؤهل، وليست تفعيلًا لـContext Builder V2 أو
NeedContext في قرارات الوكلاء. لا تثبت تكافؤ الجودة أو توفير التكلفة، ولا تحل
قيد 4K. التغيير محلي للمراجعة؛ لا نشر أو تعديل لـPR #3 في هذه المهمة.

## ما يعمل الآن

- يبقى `full` الافتراضي. بناء الطلب، prompts، schema، `ActionProposal`، الإصلاح
  المحدود، محاسبة ميزانية الحلقة، بوابات التنظيم والتنفيذ لم تتغير.
- `observe` يسجل ملف `context-metrics.jsonl` بجانب transcript، بعد طلبات المزود
  التي وصلت إلى محاولة dispatch. يتضمن نسخة تشخيصية versioned وهوية actor/role/tick،
  بصمة الطلب، أحجام أقسام الرسالة بالبايت وتكرار serialization المتطابق، والاستخدام.
  القيم الخاصة نفسها لا تُنسخ إلى هذا الملف؛ مسارات الحقول والبصمات ليست مدخلات للوكيل.
- الاستخدام المحايد للمزود يفصل input/output، الطلبات، تكلفة Coordinator، format
  repairs، زمن الطلب، والقيم المجهولة والمحجوزة. لا يعيد تعريف المقاييس البحثية.
- لا tokenization أو HTTP إضافي داخل الرصد. العدد الفعلي الكامل يأتي من response.
  أعداد الأقسام غير المتاحة تبقى `null`، ولا يُعرض حجم UTF-8 باعتباره token حقيقيًا.
- أخطاء الرصد الاختياري تحذر وتُسجل في `ContextManager.last_error`، ولا تستبدل نتيجة
  المزود أو خطأه. أخطاء ما قبل dispatch تبقى في مسار transcript القديم، ولا تُحسب
  كاستدعاءات مزود حقيقية.
- `experimental_compact` مرفوض صراحة في المسار الإنتاجي، حتى قبل أي fallback أو
  HTTP. تجارب V2 وقواعد الاسترجاع القديمة محفوظة مستقلة، بما فيها الأقسام التسعون
  المحجوبة؛ لم تُمنح أي صلاحية جديدة ولم تتغير ملكية sessions.

## اختبار عمر الفوري: لا Ollama ولا CybORG ولا ملفات خاصة

من جذر نسخة المستودع التي تحتوي commits هذه المهمة، فعّل بيئة Python للمشروع.
يحتاج المشروع Python >=3.12 واعتماداته المعلنة في `pyproject.toml` فقط. إن كانت
البيئة غير موجودة، طريقة المشروع هي إنشاء `.venv` ثم `pip install -e '.[dev]'`؛
لا نثبت شيئًا عالميًا. على Windows يمكن استخدام `.venv\Scripts\python.exe` بدل
`python`، وعلى Linux/macOS مفسر `.venv/bin/python`.

الاختبار العام الذي تحققنا منه مع منع قراءة `.local` الخاصة بالكامل:

```powershell
python -B -m pytest tests/test_context_management.py tests/test_provider_accounting.py tests/test_contracts_and_transport.py tests/research/test_context_builder_v2.py -m "not engine" -k "not test_saved_contexts_exact_reconstruction_without_mutation" -q -p no:cacheprovider
```

النتيجة هنا: **48 passed، 1 deselected**، مع صفر محاولات قراءة للأدلة الخاصة.
الاختبار المستبعد يعتمد على سياقات تاريخية خاصة، ولا يُدّعى نجاحه في هذا الأمر.
تشمل الاختبارات مقارنة Full/observe للطلب والقرار والميزانية والـtranscript،
العقود، المصدر والتوقيت، الاسترجاع المصرح وغير المصرح، وعزل أدوار الوكلاء.

تشغيل smoke غير هجومي برد MockTransport ثابت وقرار Sleep فقط:

```powershell
python -B -m tools.context_management_smoke --mode full --output .local/team-full-01
python -B -m tools.context_management_smoke --mode observe --output .local/team-observe-01
```

اختر مجلدًا جديدًا لكل مرة؛ الأدوات ترفض الكتابة فوق نتائج موجودة. هذه ليست
طلبات نموذج حقيقي: المخرجات موسومة `MOCK_ONLY_NO_MODEL_OR_ENGINE`، وعدد
`actual_model_calls` يساوي صفرًا. لا عملية engine ولا /api/chat حقيقية.
في التنفيذ المتحقق هنا تطابقت بصمتا الطلبين، وكلاهما أعاد Sleep. الاستخدام
الوهمي 64 input و16 output في كل ذراع، وليس قياسًا لكفاءة Qwen.

لفحص الملف التشخيصي على Windows:

```powershell
Get-Content -LiteralPath .local/team-observe-01/context-metrics.jsonl
```

مثال الرصد الوهمي: 819 بايت للرسالة، ثلاث مجموعات serialization متكررة، أكبر
قيمة مكررة 332 بايت، و**صفر tokens محفوظة فعليًا**. التكرار في موضعين لا يثبت
أن حذف أحدهما يحافظ على المعنى أو الصلاحيات. المجموعات قد تتداخل ولا تجمع
باعتبارها مقدار توفير قابلًا للتطبيق.

## التكلفة والتوكنات

تقرير الاستخدام دون أسعار لا يصنع تكلفة مالية:

```powershell
python -B -m tools.context_usage_report --transcript .local/team-observe-01/provider-transcripts.jsonl
```

مثال بأسعار **افتراضية معلنة فقط** من fixture الموجود، لا أسعار API حالية:

```powershell
python -B -m tools.context_usage_report --transcript .local/team-observe-01/provider-transcripts.jsonl --pricing tests/research/fixtures/context_break_even_assumptions_v1.json --assume-no-cache
```

النتيجة الحسابية للعينة الوهمية: `0.000096 ILLUSTRATIVE_UNITS` عند إدخال 1
وإخراج 2 لكل مليون. `--assume-no-cache` افتراض معلن لأن إصابات الكاش غير مقاسة؛
بدونه تبقى التكلفة مجهولة عند غياب معلومات الكاش. لا تدخل safety reservations
أو unknown budget reservations ضمن actual billed tokens. لا تسعّر الزمن أو
الكهرباء أو رسوم المنصة ضمن هذا الحاسب الخطي.

`measured_latency_seconds` يجمع زمن الطلب المسجل في المزود؛ لا يشمل إعداد السياق
والعداد السابق للإرسال أو عمل الرصد اللاحق. لا يُعرض كتوقيت الحلقة الكلي.
تعداد retrieval rounds يساوي صفرًا هنا لأن الاسترجاع لم يُفعّل.

يوجد تحليل منفصل اختياري `--section-tokens` لملف يحتوي سجل طلب واحد فقط، ضمن
نطاق Ollama/Qwen/GGUF/DLL/renderer المثبت. يستخدم عداد vocabulary وmetadata
محلية، لا generation، لكنه يحتاج الإعداد المحلي المؤهل. ليس جزءًا من smoke
العام، ولم يُنفذ على نموذج في هذه المهمة. خارج النطاق يفشل بوضوح. يقيس template
وsystem/user ومساهمة إزالة كل قسم من نسخة للعد فقط؛ مساهمات الأقسام marginal
وغير قابلة للجمع. **الطلب المنفذ لا يتغير ولا تُرسل نسخ العد للتوليد.**

## تفعيل observe في backend ثم الرجوع إلى full

بعد اختبار الأوامر الوهمية، يمكن تهيئة backend للرصد عبر متغير جلسة فقط:

```powershell
$env:ABSTRACTCYBERSIM_CONTEXT_MODE = "observe"
python -B -m backend.app.cli serve --port 8787
```

هذا أمر تشغيل الخدمة المعتاد، وليس تفويضًا لبدء run أو inference. لا تنشئ أو
تتقدم في حلقات حقيقية دون إذن منفصل. أعد تشغيل backend يدويًا إذا كان يعمل
بالفعل؛ اختيار الوضع يحصل عند إنشاء Cognition. لا نغير config ملفات أو خطة طاقة.

الرجوع الكامل إلى السلوك الافتراضي:

```powershell
$env:ABSTRACTCYBERSIM_CONTEXT_MODE = "full"
```

ثم أعد تشغيل backend يدويًا. عند غياب المتغير يبقى full أيضًا. اسم غير معروف
أو `experimental_compact` يرفض بوضوح. لا توجد UI تدّعي أن الاختصار جاهز للإنتاج.
ملفات الرصد الخاصة تبقى في مجلد run المستبعد من Git؛ لا ترسلها مع source code.

## ما لا يزال تجريبيًا، وما يمنع live على جهاز عمر

- Context Builder V2 وNeedContext ما زالا offline/neutral prototypes. نجاح
  الاسترجاع سابقًا لا يثبت صحة الإسناد أو توفيرًا: Full نجح 2/2 واستخدم 1549
  token، مقابل نجاح V2 في 1/2 واستخدام 3091. لا تأهيل جودة مكافئة هنا.
- لم نفحص جهاز عمر؛ لا نعرف RAM أو نموذج Ollama أو بصماته أو حد السياق عنده.
  الـsmoke العام لا يحتاج تلك الموارد. أي live محايد لاحق يحتاج preflight
  مطابقًا وخطة جديدة وتفويضًا مستقلًا، لا إعادة استخدام authorization قديم.
- الـnative counter الحالي Windows/pinned-assets scope. لا يفترض دعم أي
  نسخة Ollama أو جهاز أو مزود جديد. الرصد لا يحل 4K ولا يزيد num_ctx ولا يزيل
  أدلة لتجاوز السعة. أخطاء ContextExceeded تبقى صريحة.
- لا ادعاء بأن 900 ثانية best-effort هي حد نظام تشغيل صلب، أو أن daemon
  الخارجي يتوقف فور إلغاء HTTP. لا تغييرات watchdog أو engine في هذه المهمة.
- تغير source fingerprint مع إضافة ملفات الكود. لا تُرقّ الأدلة أو الشواهد
  العلمية السابقة تلقائيًا إلى هذه المراجعة؛ لا دراسة أو calibration جديدة.

## المتبقي لدعم Chat API مدفوع — دون تنفيذه الآن

1. محول مزود صريح داخل واجهة Cognition الحالية، مع إضافة enum/schema/config
   المعلنة واختبارها؛ لا تبديل تلقائي أو fallback إلى cloud.
2. ربط هوية النموذج والـstructured output والمخرجات بعمليات التحقق الحالية؛
   المحافظة على محاسبة كل call وrepair وCoordinator.
3. تحويل usage الرسمية إلى `context_usage_v1`: input/output والكاش والزمن،
   والقيم المفقودة كقيم مجهولة. عقد Usage وPricing يقبل ذلك الآن دون تنفيذ API.
4. سياسة tokenizer/reservation/context scope مناسبة للمزود؛ لا إعادة تسمية
   عداد Ollama أو أعداد البايت بأنها عداد دقيق لموديل cloud.
5. مفاتيح backend لا تُسجل، وموافقة واضحة على إرسال البيانات الخاصة، وأسعار
   يزوّدها المستخدم مع حدود مالية ووقت/طلبات وإلغاء محافظ، دون إعادة محاولات خفية.
6. اختبارات HTTP وهمية ثم معايرة محايدة محدودة بتفويض منفصل. لا قرارات هجومية
   أو مقارنة علمية قبل التأهيل المطلوب. لا API مدفوع نُفذ بهذه المهمة.

## Git والمراجعة

حُفظت التجارب السابقة في commit محلي مستقل، ويُحفظ تحسين الرصد واختباراته
في commit منفصل للمراجعة. بقي الملف الفارغ القديم
`abms_cyber/agents/cognition/prompts.py` غير متتبع ولم يُحذف أو يُضم إلى التغيير.
لم تُنشر التغييرات ولم يُعدّل PR #3 ولم يُدفع شيء إلى team repository. يحتاج
عمر نسخة تحتوي commits المراجعة؛ لا نفترض أن الفرع المنشور القديم يتضمنها.
بعد مراجعة النتائج يمكن تفويض مشاركة الفرع في مهمة منفصلة، دون force أو merge.
