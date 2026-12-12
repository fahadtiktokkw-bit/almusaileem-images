# IMAGE-MANIFEST — فهرس الأصول

> ملف مولّد آليًا بواسطة `tools/generate_manifest.py` — لا تحرّره يدويًا.
> الفهرس الكامل لكل أصل (المسار، البراند، ALT، النوع، الأبعاد/المدة، الحجم، الاستخدام، الحالة) في [`manifest.json`](manifest.json).

## ملخص

- إجمالي الأصول: **1913** (صور: 1891، فيديو: 22)
- الحجم الإجمالي: **393.2 MiB**
- أصول بلا ALT مؤكد (`needs_alt`): **1910**
- أصول بلا براند مؤكد (`needs_brand`): **1220**

## حسب البراند

| البراند | العدد |
|---|---:|
| `alkhattaba` | 24 |
| `almaghair` | 43 |
| `almusaileem` | 387 |
| `microcement-kuwait` | 2 |
| `sabbagh-kuwait` | 83 |
| `stone-substitute` | 148 |
| `tajdeed-hamamat` | 6 |
| `unknown` | 1220 |

## حسب الحالة

| الحالة | العدد |
|---|---:|
| `needs_alt` | 690 |
| `needs_alt_and_brand` | 1220 |
| `ok` | 3 |

## قواعد التصنيف

- البراند يُستنتج بحذر من مسار/اسم الملف؛ عند الشك يبقى `unknown` مع `needs_brand` — لا يُنسب أصل لبراند بالظن، ولا تُخلط البراندات.
- ALT لا يُختلق: يأتي فقط من `manifest-overrides.json` بعد تأكيد بشري. الأصول القديمة بلا ALT مؤكد تبقى `alt: ""` مع `needs_alt`.
- `actual_or_illustrative`: قيمة `actual` فقط لما يثبت أنه مشروع فعلي (اسم صريح أو تأكيد في overrides)، و`illustrative` لما يصرّح الاسم بأنه توضيحي/تصميم، وغير ذلك `unknown`.
- لا يُنقل أي ملف ولا يُحذف ولا يُعاد تسميته حتى لا تنكسر الروابط المنشورة.

## التوليد والتحقق

```bash
python3 tools/generate_manifest.py          # إعادة توليد manifest.json وIMAGE-MANIFEST.md
python3 tools/generate_manifest.py --check  # فشل إن كان الفهرس المرفوع غير محدّث
python3 tools/validate_manifest.py          # تحقق: براند/ALT للأصول الجديدة + الاستثناءات
```

الأصول القديمة غير المصنّفة مسجّلة في `manifest-exceptions.json` كاستثناءات موثّقة حتى لا ينكسر CI فورًا؛ أي أصل جديد خارج الاستثناءات يجب أن يكون له براند معروف وALT مؤكد في `manifest-overrides.json` قبل الدمج.
