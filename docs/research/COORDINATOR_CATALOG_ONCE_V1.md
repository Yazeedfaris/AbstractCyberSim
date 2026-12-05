# Coordinator Public Catalog Once — increment تجريبي V1

الفرع: review/context-full-guardrails. المراجعة: 2026-12-05.
هذه إضافة serialization واحدة داخل أداة التحليل القائمة، لا تغيير إنتاجي
ولا roadmap أو إطار استرجاع جديد. لا inference أو CybORG في هذه المهمة.

## التكرار المثبت والحل المحدود

Run يضع PUBLIC_CATALOG أعلى مدخل Coordinator، وتضع تقارير العاملين نسخة منه
داخل payload.catalog. وجدنا في ثمانية طلبات تاريخية أن الكتلة نفسها، إصدار
minimal_access_v1، تتكرر ثلاث مرات: 1640 بايت لكل نسخة. وهي أكبر كتلة متطابقة؛
الكتلة التالية كانت 461 بايت أو أقل. ليست كل أجزاء التقارير متكررة.

الخيار المعزول `--experimental-coordinator-catalog` في أداة analyze:

- يُبقي top-level catalog كاملًا وبنفس الاسم والمحتوى.
- يستبدل **نسخ PUBLIC_CATALOG المطابقة حرفيًا فقط** في التقارير بوصف مقروء:

```json
{
  "public_definitions": "Identical public definitions are shown in the top-level catalog.",
  "scope": "This report only. Not evidence, observed capability, session ownership or permission transfer."
}
```

- لا يستخدم interned_v1 أو مراجع لمسارات بيانات عامل آخر. لا يغير sessions،
  known، candidates، recent_actions، research_evidence، tokens، الأدلة أو الزمن.
- لا يدّعي أن تعريف method في الكتالوج يثبت وجود service أو capability معروفة.
- يلزم Coordinator scope مطابقًا وreport مُسلّمًا من عامل موجود مع أزمنة صحيحة؛
  مصدر خاص أو تسليم غير متحقق يفشلان قبل القياس. يستخدم مدقق provenance القائم.
- اختلاف top-level catalog عن النسخة العامة المثبتة يعيد Full دون اختصار.
  اختلاف catalog أحد التقارير يبقي ذلك التقرير كاملًا ويُسجّل fallback صراحة.
- يسجل manifest محليًا به indices وبصمات المصدر/العرض وScope. الاستعادة تعتمد
  عليه وعلى النسخة العامة الباقية، وتتحقق من hash الرسالة الأصلية. لا يُرسل
  manifest إلى النموذج. Scope وبصمة البيانات لا تشكلان خدمة authorization.

`experimental=False` يعيد العرض الكامل. لا يوجد import أو hook جديد في
backend/app/providers.py أو runs.py، ولا flag إنتاجي جديد. محاولة استخدام
coordinator_public_catalog_once_v1 كـABSTRACTCYBERSIM_CONTEXT_MODE مرفوضة.

## قياس الطلب الكامل، دون نموذج

استُخدم renderer/Qwen/GGUF/libllama المثبت؛ vocabulary فقط، دون HTTP. طابق
baseline **8/8 prompt_eval_count** تاريخية. بقي system prompt وschema وكل
خيارات التوليد كما هي. تغير محتوى user message عند catalog فقط، وشمل القياس
عبارات البديل كاملة؛ لم تُحسب وفورات البايت باعتبارها tokens.

| الحالة | Full input | Catalog-once input | التوفير |
|---|---:|---:|---:|
| التاريخي 1 | 2462 | 1834 | 628 |
| التاريخي 2 | 2784 | 2156 | 628 |
| التاريخي 3 | 3125 | 2497 | 628 |
| التاريخي 4 | 2338 | 1710 | 628 |
| التاريخي 5 | 2657 | 2029 | 628 |
| التاريخي 6 | 3094 | 2466 | 628 |
| التاريخي 7 | 2462 | 1834 | 628 |
| التاريخي 8 | 2784 | 2156 | 628 |
| المجموع | 21706 | 16682 | **5024، نحو 23.1%** |
| fixture عام، دون evidence خاصة | 1625 | 997 | 628 |

أُزيلت 16 نسخة serialization من الكتالوج عبر الطلبات الثمانية، مع الإبقاء
على نسخة عامة لكل طلب ووصفٍ لكل تقرير. net user bytes أقل بـ2892 لكل طلب.
استُعيدت الرسالة الأصلية حرفيًا في 8/8. كل الطلبات تلائم السعة الأصلية 24576
بعد حجوزتي output=512 وsafety=1024؛ لم نرفع السعة أو ندّع تأهيل 4K جديدًا.

هذه أعداد إدخال **مقاسة offline للطلب المقترح**. output البديل، total usage
والزمن وجودة قرار النموذج مجهولة. لا أسعار أو تكلفة API مفترضة. التوفير الفعلي
في pipeline الإنتاجي **صفر** لأنه لم يُفعّل التمثيل هناك.

## حفظ المعلومات والاختبارات

تختبر الحالات العامة المصدر وتوقيت الملاحظة/الاستلام، دليلين متعارضين، sessions
بنفس الرقم لمالكين مختلفين، تقريرًا غير مسلم، recipient/sender خاطئًا، وقتًا
مستقبليًا، catalog مختلفًا، فساد manifest وتجاوز السعة. لا نقل ملكية أو permission.

النتائج: 82 اختبارًا عامًا متعلقًا نجح، و457 regression ناجح، صفر فشل،
36 فحصًا اختياريًا للعد التاريخي مستبعدًا. الأعداد متداخلة. إخفاق أولي في
المجموعة الأوسع كشف أن fixtures الـbenchmark الوهمية تأخذ فرع الجهاز الحقيقي؛
ثبتنا الفرع الموافق داخل fixtures فقط. بوابة الفرع الحي لم تتغير، واختبار جديد
يثبت أن _mocked=True لا يتجاوزها. prompts وV3 وscoring ومفاتيح الإجابة لم تتغير.

## إعادة الإنتاج لعمر

Python >=3.12 واعتمادات المشروع وpytest. لا أصول موديل أو ملفات خاصة مطلوبة
للاختبارات والـsmoke الوهمي:

```powershell
python -B -m pytest tests/research/test_coordinator_catalog_serialization.py tests/test_context_management.py tests/test_provider_accounting.py tests/test_contracts_and_transport.py tests/research/test_ollama_context_policy.py -m "not engine" -q -p no:cacheprovider
python -B -m tools.context_management_smoke --mode full --output .local/omar-catalog-full-01
python -B -m tools.context_management_smoke --mode observe --output .local/omar-catalog-observe-01
```

للعد الفعلي فقط، يلزم Windows AMD64 وأصول العداد المطابقة لـOllama 0.40.16 /
qwen3.5:4b وfingerprints في token_counting.py. الأداة لا تثبت أو تنزل شيئًا:

```powershell
python -B -m tests.research.context_experiments.analyze --count-offline --experimental-coordinator-catalog --public-coordinator-fixture --output .local/omar-catalog-count-01.json
```

المتوقع 1625→997 وlive_calls=0 وproduction_wiring=false. اختر ملفًا جديدًا؛
لا كتابة فوق الأدلة. من دون --count-offline تكون النتيجة preview فقط. من دون
الخيار التجريبي لا يُطبق إسقاط catalog. لا endpoint توليد في هذا المسار.

## جاهزية اختبار التوافق

مقبول هندسيًا **لتحضير اختبار توافق نموذج محدود منفصل التفويض** باستخدام
fixture عام؛ ليس تأهيلًا لجودة Coordinator ولا إذنًا بتنفيذ live decisions.
المتبقي: التحقق أن النموذج يفهم الوصف ويحافظ على bindings والقيود ويعطي جوابًا
صحيحًا تحت العقد المحدد، مع usage وزمن فعليين. لا يكفي hash الاستعادة لإثبات
ذلك. لا توجد خطة حي جديدة أو harness تنفيذ جديد في هذا increment.

Full وobserve والبوابات الأصلية كما هي. لا commit أو push أو PR أو merge
في هذه المهمة؛ الأدلة السابقة محفوظة والتغيير محلي للمراجعة.
