# 地区材料与截面目录

在 2D 或 3D FEA 中打开 **Define → Materials** 或 **Define → Section Properties → Frame Sections**，在 **Standards Catalog → Standards region** 中选择 **United States**、**Australia** 或 **New Zealand**。地区偏好由两个菜单及板壳厚度选择器共用，并保存在当前浏览器。原有澳新合并偏好会打开澳大利亚目录。**Custom** 用于录入自定义定义，**In Model** 显示当前模型的定义。杆件截面可同时导入其所选材料。用 **Assign** 将已加入模型的定义赋给构件。

目录项加入模型时保存数值、地区、条目标识和来源版本。2D 构件通过赋值保存分析参数快照，3D 构件引用项目库。目录版本更新或地区切换只影响后续选用。旧项目的澳新合并来源标识仍可读取。通过 JSON 导出的项目可带上已导入的库项。

## 数据来源

| 地区 | 分类 | 数据依据 |
| --- | --- | --- |
| 美国 | 钢截面 | AISC Shapes Database v16.0。收录 1,660 项，包括轧制工字型钢、槽钢、单角钢、剖分 T 型钢、HSS 和钢管。 |
| 澳大利亚、新西兰共用 | AS/NZS 钢材、钢截面和铝材 | 97 项现有 Beam FEA NZ v6 数据中的 UB、UC、PFC、等边角钢，以及 251 项 AusTube Mills 2013 年第 3 部分的 CHS、SHS、RHS。铝材使用 AS/NZS 1866 的产品类别和厂家规格。 |
| 美国 | 材料与其他截面 | ACI 318 普通重混凝土、ASTM 钢材与铝材、AWC NDS 与 PS 20 干材规格，以及厂家铝材和单片玻璃产品规格。 |
| 澳大利亚 | 木材、混凝土和玻璃 | AS 1720.1 的 MGP10、MGP12 与澳洲供货尺寸，AS 3600 普通重混凝土，AS 1288 单片玻璃。 |
| 新西兰 | 木材、混凝土和玻璃 | NZS AS 1720.1 的 SG8、SG10 与新西兰干燥木材尺寸，NZS 3101 普通重混凝土，NZS 4223 单片玻璃。 |

混凝土梁柱和板厚系列是建模尺寸预设。截面详情区分出版表的属性与名义几何计算值。钢角的惯性矩按主轴导入，构件局部轴由工程模型指定。对出版表未提供的有效剪切面积，仅在适用的理想几何范围内生成近似值，其他截面需填写数据才能用于 Timoshenko 分析。木材 E 采用顺纹值，材料求解模型采用各向同性线弹性。玻璃目录包含单片玻璃厚度，夹层玻璃需要单独建模。条目按引用的版本编制，项目适用的规范版本、供应商尺寸和产品牌号由项目确定。

## 维护数据

- `frontend/src/core/catalog/materialCatalog.ts` 管理材料牌号、来源与参数。`sectionCatalog.ts` 管理名义尺寸和板壳厚度系列。
- `frontend/src/core/catalog/data/` 保存从原始表格提取的数值。`frontend/scripts/import-section-catalogs.py` 从已下载的原始文件生成 JSON。浏览器按地区加载对应数据包。
- AISC 的原始值使用英寸、平方英寸和四次方英寸。ATM 保存原表的毫米尺寸、平方毫米面积和百万四次方毫米惯性矩。导入模型前统一换算至毫米、平方毫米和四次方毫米。
- AISC 工作簿 `aisc-shapes-database-v160-3.xlsx` 的 SHA-256 为 `e08bea15bbe475e78251292e5f543ff5a11d16b59c9d6af47aec700f8f57f050`。[AISC Shapes Database](https://www.aisc.org/aisc/publications/steel-construction-manual/shapes-database-v160/)
- AusTube Mills 2013 PDF 的 SHA-256 为 `9e5ddc90271d6acbdfef54f5f0d48b85cfff7a24e272b8bffdacc7f689b8991a5`。[AusTube Mills Design Capacity Tables](https://www.austubemills.com.au/wp-content/uploads/sites/9/2022/02/atm_dct_sshs_aug13_new-1.pdf#page=28)

```powershell
python frontend/scripts/import-section-catalogs.py --aisc path/to/aisc-shapes-database-v160-3.xlsx --atm path/to/atm_dct_sshs_aug13_new-1.pdf
```

ATM 提取需要 PyMuPDF。各地区的回归测试覆盖条目数量、典型值、单位换算和项目往返保存。
