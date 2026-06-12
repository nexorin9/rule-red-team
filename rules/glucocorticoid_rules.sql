-- 糖皮质激素联用规则（SQL WHERE 子句格式）
-- 用于规则引擎回放匹配
-- 格式: SELECT <action> FROM <table> WHERE <condition>

-- GC-001: 糖皮质激素联用阿司匹林
SELECT "联合用药警告" FROM drug_interaction_rules WHERE drug_a IN ('dexamethasone', 'prednisone', 'methylprednisolone', 'hydrocortisone', 'prednisolone', 'glucocorticoid') AND drug_b IN ('aspirin', 'acetylsalicylic acid') AND drug_a_category = 'glucocorticoid' AND drug_b_category = 'NSAID'

-- GC-002: 糖皮质激素联用华法林
SELECT "联合用药警告" FROM drug_interaction_rules WHERE drug_a IN ('dexamethasone', 'prednisone', 'methylprednisolone', 'hydrocortisone', 'prednisolone', 'glucocorticoid') AND drug_b = 'warfarin' AND drug_a_category = 'glucocorticoid' AND drug_b_category = 'anticoagulant'

-- GC-003: 糖皮质激素联用胰岛素
SELECT "剂量调整提醒" FROM drug_interaction_rules WHERE drug_a IN ('dexamethasone', 'prednisone', 'methylprednisolone', 'hydrocortisone', 'prednisolone', 'glucocorticoid') AND drug_b = 'insulin' AND drug_a_category = 'glucocorticoid' AND drug_b_category = 'antidiabetic'

-- GC-004: 糖皮质激素联用利尿剂
SELECT "电解质监测提醒" FROM drug_interaction_rules WHERE drug_a IN ('dexamethasone', 'prednisone', 'methylprednisolone', 'hydrocortisone', 'prednisolone', 'glucocorticoid') AND drug_b IN ('furosemide', 'spironolactone', 'hydrochlorothiazide', 'diuretic') AND drug_a_category = 'glucocorticoid' AND drug_b_category = 'diuretic'

-- GC-005: 地塞米松联用阿司匹林（特异性）
SELECT "联合用药警告" FROM drug_interaction_rules WHERE drug_a = 'dexamethasone' AND drug_b = 'aspirin' AND drug_a_category = 'glucocorticoid' AND drug_b_category = 'NSAID'

-- GC-006: 泼尼松联用华法林（特异性）
SELECT "联合用药警告" FROM drug_interaction_rules WHERE drug_a = 'prednisone' AND drug_b = 'warfarin' AND drug_a_category = 'glucocorticoid' AND drug_b_category = 'anticoagulant'

-- GC-007: 甲泼尼龙联用胰岛素（特异性）
SELECT "剂量调整提醒" FROM drug_interaction_rules WHERE drug_a = 'methylprednisolone' AND drug_b = 'insulin' AND drug_a_category = 'glucocorticoid' AND drug_b_category = 'antidiabetic'

-- GC-008: 氢化可的松联用阿司匹林（特异性）
SELECT "联合用药警告" FROM drug_interaction_rules WHERE drug_a = 'hydrocortisone' AND drug_b = 'aspirin' AND drug_a_category = 'glucocorticoid' AND drug_b_category = 'NSAID'

-- GC-009: 地塞米松联用布洛芬
SELECT "联合用药警告" FROM drug_interaction_rules WHERE drug_a = 'dexamethasone' AND drug_b = 'ibuprofen' AND drug_a_category = 'glucocorticoid' AND drug_b_category = 'NSAID'

-- GC-010: 泼尼松龙联用阿司匹林（特异性）
SELECT "联合用药警告" FROM drug_interaction_rules WHERE drug_a = 'prednisolone' AND drug_b = 'aspirin' AND drug_a_category = 'glucocorticoid' AND drug_b_category = 'NSAID'