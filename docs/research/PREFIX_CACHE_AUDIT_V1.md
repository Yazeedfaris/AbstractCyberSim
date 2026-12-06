# تدقيق بادئة المطالبة — DOCUMENT ONLY

2026-12-06. قرار ضغط السياق NO-GO نهائي. لا cache implementation أو إعادة ترتيب
مطالبات أو تغيير keep_alive أو parallelism أو خدمة Ollama في هذا التدقيق.

## الدليل والطريقة

نفس 36 Worker frames المعاد بناؤها و8 Coordinator requests المحفوظة. تعني أرقام العامل
فرصة بادئة في إعادة البناء، **لا سلوك HTTP تاريخيًا مثبتًا**. الطلبات مرتبة ضمن نفس
episode، actor، role، model، options وgrammar/config المتوافقة. لم تجمع actors أو
episodes أو schemas المختلفة. الأزواج consecutive منطقيًا داخل تلك المجموعة؛ قد تتخللها
طلبات أدوار أخرى فعليًا. لا دليل على استمرارية cache slot أو instance أو بقاء النموذج.

تم التقاط مصفوفات token IDs من الاستدعاء نفسه لـllama_tokenize داخل native_counts
القائم. الـABI والـDLL والـGGUF والقالب كما هي، وvocabulary-only مؤكد دون tensors أو
sampler أو inference context. لا native entry point جديد ولا tokenizer بديل. العملية
الفرعية معزولة، HTTP ممنوع فيها، وinput محدود إلى 2 MiB ومهلة helper الحالية 30s.
طابقت أطوال المصفوفات الأعداد التاريخية المثبتة لجميع الـ44، قبل مقارنة token IDs.
لا تحفظ مصفوفات IDs القابلة لإعادة بناء النصوص، ولا ينشر prompt خاص أو مسار مضيف.

أول token غير مشترك = طول البادئة +1، بترقيم يبدأ من 1. هذا قياس token دقيق.
التصنيف الدلالي يعتمد **أول اختلاف نصي** في JSON الأصلي، منفصلًا عن موضع token؛
حد token→byte الدقيق **UNKNOWN** دون piece mapping. لا تسمى مقارنة bytes قياس cache.

## النتائج

التصنيف المحدد قبل القياس: أقل من 10% فرصة ضئيلة، من 10% إلى أقل من 50% متواضعة،
ومن 50% كبيرة. النسبة الموزونة = مجموع prefix tokens / مجموع input tokens للطلب اللاحق
في الأزواج المؤهلة؛ ليست نسبة توفير latency أو رموز مستهلكة.

| المقياس | Worker، معاد بناؤه | Coordinator، محفوظ |
|---|---:|---:|
| الأزواج المؤهلة | 22 | 5 |
| إدخال الطلبات اللاحقة | 85486 | 14444 |
| البادئة المشتركة مجتمعة | 16616 | 1853 |
| النسبة الموزونة | 19.44% | 12.83% |
| طول البادئة min / median / max | 345 / 905 / 1045 | 298 / 419 / 419 |
| نسبة البادئة الفردية min / max | 4.64% / 36.03% | 9.63% / 15.05% |
| أبكر موضع غير مشترك | 346 | 299 |
| التصنيف | متواضعة | متواضعة |

في Worker: أول اختلاف نصي داخل native في 8 أزواج، وhosts في 14. نطاق أول token غير
مشترك 346–1046. هذه حالة ومعلومات مضيفين متغيرة، لا دليل أن identifiers زائدة.
في Coordinator: أول اختلاف نصي في tick في الأزواج الخمسة، عند مواقع token غير مشتركة
299 أو420. tick يأتي قبل التقارير والكتالوج الطويل في الترتيب المحفوظ.
ظهرت catalog subtrees بعد موضع الاختلاف النصي في 8 أزواج Worker وكل أزواج المنسّق.
لم يتغير ترتيب مفاتيح الجذر في الأزواج الـ27؛ اختلاف إصدارات system التاريخية عُزل
ضمن حلقاتها. النتائج تعتمد على الترتيب الأصلي؛ لم تجر تجربة إعادة ترتيب أو rendering جديد.

## ماذا لا تثبت النتيجة؟

actual_cache_hits وcached_input_tokens وlatency_savings: **UNKNOWN**. لم تقاس
ذاكرة runner أو server-side cache slots أو retention أو log hit مرتبط بكل زوج.
حتى مع prefix مطابق، قد يتغير slot أو يفرغ cache أو unload أو تتداخل طلبات أخرى.
keep_alive لا يثبت الاحتفاظ بـKV prefix. لم نفترض إعادة استخدام بين actors أو instances.
مطابقة البادئة لا تخفض طول input المحسوب ولا رسوم مزود مفترض، ولا تثبت سرعة أعلى.

القرار: **DOCUMENT ONLY**. لا يبرر هذا التدقيق تغيير سلوك الإنتاج أو إعادة فتح ضغط السياق.

## إعادة الإنتاج والفحوص

اختبارات عامة لا تحتاج نموذجًا أو بيانات خاصة:

```powershell
python -B -m pytest tests/research/test_prefix_capacity_audit.py tests/research/test_context_token_breakdown.py -q -p no:cacheprovider
python -B -m tests.research.context_experiments.prefix_capacity_audit
```

الثاني preview فقط. المراجع صاحب البيانات المأذونة نفسها والأصول المثبتة يستطيع عدها
دون Ollama أو أي توليد، إلى output جديد:

```powershell
python -B -m tests.research.context_experiments.prefix_capacity_audit --baseline .local/final-context-efficiency-20261206/baseline.json --output .local/team-prefix-audit-01.json
```

لن ينشئ فقد البيانات أو فشل tokenizer أرقام cache بديلة من bytes. نتائج هذا التدقيق محليًا
في .local/context-closure-20261206/prefix-audit.json، خارج Git. أصلحت مشكلة استدعاء
العملية الفرعية عند التشغيل بـ-m (__main__) في أداة التدقيق فقط، مع اختبار انحدار؛ لم يكن
ذلك فشل نموذج، ولم يتغير tokenizer الإنتاجي أو أي مطالبة أو دليل قديم.
