# 科研数据分析报告（local-iris-001）

- 状态：**success**｜α = 0.05｜seed = 20261215
- 流水线：import(complete) → align(complete) → clean(complete) → analyze(complete) → visualize(complete) → report（本报告）

## 1. 数据与字段对齐
- 输入数据文件：iris.csv
- `iris.csv`：150 行 × 5 列；重复行 3；字段：sepal_length, sepal_width, petal_length, petal_width, species
- `iris.csv` 单位（来自字典）：sepal_length:cm, sepal_width:cm, petal_length:cm, petal_width:cm

## 2. 数据清洗（逐步留痕）
### iris.csv（150 → 150 行）
- 缺失码→NA：共 0 处
- 去重：发现 3 行重复但未删（默认只记录不删（完整重复行可能是真实重复观测）；确认属录入重复可在 plan 设 drop_duplicates:true 或 dedupe_subset）
- 异常值（IQR, k=1.5, flag）：sepal_width:4

## 3. 统计分析与假设检验
### Q1｜group_compare（三种鸢尾花的萼片长度 sepal_length 是否存在显著差异？）
- 分组：Iris-setosa (n=50, 均值 5.006, SD 0.3525, 中位 5.0)；Iris-versicolor (n=50, 均值 5.936, SD 0.5162, 中位 5.9)；Iris-virginica (n=50, 均值 6.588, SD 0.6359, 中位 6.5)
- 正态性（Shapiro-Wilk）：Iris-setosa: W=0.9777, p=0.459513 → 正态；Iris-versicolor: W=0.9778, p=0.464737 → 正态；Iris-virginica: W=0.9712, p=0.258315 → 正态
- 方差齐性（Levene(center=median)）：p=0.00225853 → 不齐
- 检验：Welch ANOVA（方差不齐）；统计量 138.9083；df=[2, 92.21]；p=<1e-300
- 效应量：eta²=0.6187（大），95% CI [0.5383, 0.6986]
- 两两比较（Holm）：Iris-setosa vs Iris-versicolor p_adj=<1e-300*；Iris-setosa vs Iris-virginica p_adj=<1e-300*；Iris-versicolor vs Iris-virginica p_adj=<1e-300*
- 敏感性：换 Kruskal-Wallis p=8.91873e-22，结论一致
- 解读：3 组「sepal_length」整体比较：Welch ANOVA（方差不齐） 统计量 138.9083，df=(2, 92.21)，p=<1e-300，eta²=0.6187（大）。整体差异显著（p<α）；Holm 校正后两两显著：Iris-setosa vs Iris-versicolor、Iris-setosa vs Iris-virginica、Iris-versicolor vs Iris-virginica。

### Q2｜correlation（花瓣长度 petal_length 与花瓣宽度 petal_width 是否相关？）
- 正态性（Shapiro-Wilk）：petal_length: W=0.8764, p=7.54542e-10 → 非正态；petal_width: W=0.9026, p=1.86476e-08 → 非正态
- 检验：Spearman 秩相关；统计量 0.936；df=None；p=5.38365e-69
- 效应量：Spearman rho=0.936（），95% CI [0.9125, 0.9501]
- 95% CI：[0.9125, 0.9501]
- 敏感性：换 Pearson p=5.77666e-86，结论一致
- 解读：「petal_length」与「petal_width」的 Spearman 秩相关: r=0.936（95% CI [0.9125, 0.9501]），n=150，p=5.38e-69；相关显著。相关不等于因果。

### Q3｜describe（四个形态指标（sepal_length, sepal_width, petal_length, petal_width）的描述统计。）
- 解读：sepal_length: n=150，均值 5.8433±0.8281，中位 5.8（IQR 1.3），范围 4.3–7.9；sepal_width: n=150，均值 3.054±0.4336，中位 3.0（IQR 0.5），范围 2.0–4.4；petal_length: n=150，均值 3.7587±1.7644，中位 4.35（IQR 3.5），范围 1.0–6.9；petal_width: n=150，均值 1.1987±0.7632，中位 1.3（IQR 1.5），范围 0.1–2.5

## 4. 图表（选型与理由）
- Q1｜boxplot｜Q1_box.png｜组间比较：箱线图看分布/中位数/IQR/离群点，比均值±SD 更稳
- Q2｜scatter｜Q2_scatter.png｜两数值变量：散点看关系形态、离群点与线性/单调趋势
- Q3｜histogram｜Q3_hist.png｜描述性分布：直方图看形态/偏态/多峰（配合 describe 的 n/均值/SD/中位/IQR）

## 5. 结论摘要
- **Q1**：3 组「sepal_length」整体比较：Welch ANOVA（方差不齐） 统计量 138.9083

> （摘录，路径已脱敏为 /app/output；完整报告由 scripts 生成）
