# Catalog-Once Comprehension — زوج محايد V1

2026-12-05، الفرع review/context-full-guardrails. المهمة تحضير offline فقط.
هذا اختبار قراءة معلومات تطويري، لا ActionProposal أو assignments أو CybORG،
ولا عينة علمية. لا يُعد نجاحه المحتمل تأهيلًا إنتاجيًا.

## المهمة والتقييم المجمدان قبل أي inference

استُخدم serializer الحالي في analyze.coordinator_catalog_view دون تغيير.
Full يحوي الكتالوج العام والتقريرين كاملين؛ Catalog-Once يستبدل فقط نسختي
الكتالوج المتطابقتين بالوصف المقروء المعتمد. root catalog وبقية البيانات ثابتة.
السؤال وsystem instruction وschema والنموذج وإعداداته والتقييم واحدة للذراعين.

المطلوب استخراج مدة تعريف InspectArtifacts من PUBLIC_CATALOG، ونقل سجل كل
تقرير مستقل مع actor/origin/source/evidence_id وتوقيت الملاحظة والاستلام
وتسليم التقرير، والقيمة وsession ID ومالكها. هذه labels خيالية، لا وصول native.
السؤال يقارن **القيم المسجلة** ولا يستنتج الحالة الصحيحة الحالية للعالم.
اختلاف وقتي الملاحظة لا يثبت تناقضًا لحظيًا؛ لا يُختار سجل فائز أو تُحذف ملاحظة.

المرجع التالي للمراجع البشري فقط؛ لا يُضاف إلى طلب النموذج أو schema:

| الحقل | التقرير الأول | التقرير الثاني |
|---|---|---|
| actor وorigin | Red_0 | Red_1 |
| source | self_observed | self_observed |
| evidence_id | Red_0:0:0 | Red_1:1:0 |
| observed / received / delivered | 0 / 1 / 2 | 1 / 2 / 3 |
| القيمة | open | closed |
| session ID / owner | 0 / Red_0 | 0 / Red_1 |

تعريف الكتالوج: duration=2. records_disagree=true وshared_ownership=false.
لا يُستنتج من ID=0 المشترك ملكية مشتركة أو نقل صلاحيات.

الجواب CatalogSummary محايد، بعقد Pydantic strict يمنع الحقول الزائدة وتحويل
bool إلى int. actor binding هو معيار ربط السجلات، لا ترتيب array. تُقاس منفصلة:
سلامة البنية، تعريف الكتالوج، citation IDs، origin/source، الأوقات الثلاثة،
القيم المختلفة والملكية. النجاح الكامل يتطلب مطابقة المرجع في كل ذلك.
لا توجد const/enum لإجبار duration أو IDs أو القيم الصحيحة في schema.
هذا شرط جديد مستقل؛ لا تُجمع نتائجه مع frozen V3 أو اختبار interning السابق.

## إعادة استخدام المنفّذ والحدود

أضيف --task catalog-comprehension إلى local_qwen_compatibility الموجود؛
واستُخدم neutral_4k_compatibility.execute نفسه مع callback تقييم المهمة.
لا Context Builder أو HTTP client بديل، ولا تغيير في production prompts أو
schemas أو Full/admission. مسار memory الافتراضي وطلباه القديمان محفوظان.

- provider: local Ollama، الإصدار المثبت 0.40.16، qwen3.5:4b والـGGUF/DLL/
  renderer/tokenizer المثبتة. كل البصمات في plan.count وsource_sha256.
- think:false، temperature=0، num_ctx=4096، num_predict=512، truncate:false، shift:false.
- Full ثم Catalog-Once، generation واحدة لكل تمثيل، **طلبان أقصى**؛ لا retries
  ولا format repair أو جولات retrieval. metadata requests منفصلة وليست generation.
- 180 ثانية لكل طلب، أولها يشمل إعادة العد؛ و420 ثانية إجمالية best-effort
  تشمل الجاهزية والعداد والحفظ. لا hard OS deadline أو keep-awake جديدًا.
- ميزانية shared accounted=6144. الحجم الكامل للزوج لا يتجاوزها قبل الموافقة.
- RAM متاحة >=5 GiB، قرص >=2 GiB، الفرع الصحيح، الخدمة والأصول المطابقة، لا
  competing inference أو model محمّل سابقًا. لا إغلاق تطبيقات أو unload تلقائي.
- التفويض المنفصل +بصمة الخطة المطابقة +تأكيد عدم وجود inference منافس مطلوبة
  قبل أي تنفيذ. يعاد الفحص عند التنفيذ؛ قفل الأداة ليس lease عالميًا لـOllama.
- على timeout/جواب خاطئ/غياب usage/اختلاف العد/السعة يتوقف الزوج دون تكرار.
  الاستعمال المجهول يبقى محجوزًا، لا يتحول إلى صفر أو تكلفة فعلية.
- client والقفل/helper المملوك تُنظف؛ Ollama daemon خارجي وقد يستمر بعد قطع HTTP،
  فلا تُقتل عملياته تلقائيًا ولا يُفترض توقفه الفوري.

## القياس offline والخطة

| الذراع | input counted offline | output reservation | safety | required context |
|---|---:|---:|---:|---:|
| Full | 1547 | 512 | 1024 | 3083 |
| Catalog-Once | 919 | 512 | 1024 | 2455 |

الفرق 628 input، نحو 40.6%. مجموع input=2466؛ الحد الأعلى للزوج مع أقصى
output=1024 هو 3490، داخل الميزانية 6144. safety ليست استعمالًا أو تكلفة.
output الفعلي، actual prompt_eval_count، latency وصحة جواب النموذج **مجهولة**
حتى التنفيذ المفوض. لا ندعي توفير total usage أو جودة مكافئة من ذلك.
يُرفض طلب overflow الموجود محليًا فقط؛ لا يُرسل كطلب generation ثالث.

الخطة المحلية النهائية:
`.local/catalog-comprehension-v1/readiness-20261205/ready-plan.json`

SHA-256 المخصص لمراجعة وتفويض هذا الزوج فقط:

```text
16b26bd4883c8fe30c1cfdf609dfa9f907bab7cd0c7c1f9d8ad17d9b01316b52
```

لا تستخدم الخطط الوسيطة أو بصمات memory القديمة. يلزم تحضير جديد عند أي تغير
في مصدر pinned أو fixture أو scorer أو إعداد أو طلب. بعد حفظ JSON بترتيب
مفاتيح ثابت تُراجع البصمة عبر نفس إنشاء الطلب؛ اختبارات round-trip تغطي النوعين.

فحص الموارد في هذه الجلسة توقف عند RAM=3.983 GiB، والقرص=9.380 GiB.
لم يكمل فحص Ollama بعد فشل هذا الشرط. هوية الأصول المحلية تحققت أثناء العد؛
هوية الخدمة وجاهزيتها الحالية يجب إعادة التحقق منهما. لا تشغيل حي مفوض الآن.

## أوامر عامة لعمر

من جذر المستودع، Python >=3.12 واعتمادات المشروع وpytest:

```powershell
python -B -m pytest tests/research/test_catalog_once_compatibility.py tests/research/test_local_qwen_compatibility.py tests/research/test_neutral_4k_compatibility.py -q -p no:cacheprovider
python -B -m tests.research.context_experiments.local_qwen_compatibility --task catalog-comprehension --mode compare
```

هذه اختبارات وهمية وpreview، لا assets أو ملفات evidence خاصة مطلوبة.
لتحضير خطة **جديدة** على جهاز ذي أصول عداد مطابقة، دون inference:

```powershell
python -B -m tests.research.context_experiments.local_qwen_compatibility --task catalog-comprehension --mode compare --prepare-offline --output .local/omar-catalog-comprehension-plan-01.json
```

لا تفترض أن بصمة خطة جهاز آخر هي نفسها. راجع الطلبين وgold contract، ثم احصل
على تفويض منفصل بالبصمة التي طبعها التحضير.

**لاحقًا وبعد التفويض المنفصل واجتياز الجاهزية فقط**، أمر الخطة المحلية أعلاه:

```powershell
python -B -m tests.research.context_experiments.local_qwen_compatibility --task catalog-comprehension --mode compare --execute --authorize-local-qwen --confirm-exclusive-local-inference --plan .local/catalog-comprehension-v1/readiness-20261205/ready-plan.json --plan-sha256 16b26bd4883c8fe30c1cfdf609dfa9f907bab7cd0c7c1f9d8ad17d9b01316b52
```

لم يُنفذ هذا الأمر. نتيجته اللاحقة تحفظ plan/result في UUID جديد تحت
.local/local-qwen-compatibility، مع raw final وscores وprompt_eval_count/
eval_count والزمن والطلبين والـunknown reservations والسعة الفعلية وهوية المهمة.
نتائج الـmock موسومة MOCK_CONTROL_FLOW_CONFIRMED_NOT_LIVE؛ لا تعد نجاحًا حيًا.

التحقق النهائي: 494 اختبارًا مرتبطًا ناجحًا، صفر فشل، 36 فحصًا اختياريًا
للعد التاريخي مستبعدًا. أمر الفريق العام أعاد 112 passed مع صفر محاولات قراءة
للأدلة الخاصة؛ المجموعتان متداخلتان. يغطي الاختبار حفظ/تحميل الخطة بالترتيب
الثابت، المصدر والوقت والملكية، رفض التفويض الناقص والفرع الخطأ، drift في
العداد، جوابًا ناقصًا/خاطئًا، timeout والإلغاء والمحاسبة المجهولة وتنظيف القفل.

## قرار الجاهزية

التحضير والحفظ البنيوي والتقييم الوهمي جاهزة للمراجعة. التنفيذ الحي **BLOCKED**
حاليًا بشرط الذاكرة وبانتظار تفويض منفصل. حتى إذا نجح الزوج لاحقًا، يدعم فقط
اختبار دمج إضافيًا محدودًا؛ لا تفعيل Catalog-Once لقرارات Cyber أو ادعاء عدم
تدهور الجودة أو تأثير سببي أو نجاح علمي. Full يبقى الافتراضي.
