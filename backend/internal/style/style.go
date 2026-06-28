// Package style implements the v5 art-matrix (美术基底矩阵).
//
// ARCHITECTURE 7.4 defines the art-matrix as "11 美术基底 × 7 资产 = 77 套
// prompt 模板". v5.0 ships 13 built-in baselines (v4.0.22沉淀的完整规格
// + 自由添加通道). For each (baseline, asset_type) pair the style
// package produces a prompt template that prepends the baseline's
// style prefix, then concatenates the asset's specific descriptors,
// then appends the global suffix (统一锐化、颗粒、8K 等).
//
// The 13 built-in baselines are encoded as Go constants below. New
// baselines are added at runtime via the POST /api/v1/style-baselines
// endpoint; they round-trip through SQLite the same way the built-ins
// do (only with origin = "user" instead of "builtin").
//
// Why this is its own package, not just a folder of YAML: the prompt
// templates are deterministic functions of (baseline, asset_type)
// and must agree across the workflow stage that generates prompts,
// the assistant chat that explains the choice, and the audit log
// that records what was actually sent to the upstream model. A code
// registry is the cheapest way to keep all three consistent.
package style

// BuiltinID is the canonical string id for a built-in baseline.
// Format: kebab-case, prefixed with the family (anime_ / shonen_ /
// korean_ / guofeng_ / retro_ / flat_ / q版_ / realistic_). User-added
// baselines may use any id; collisions are rejected at registration
// time.
type BuiltinID string

const (
	// 第一类：日系 TV 动画
	IDAnimeTVStandard  BuiltinID = "anime_tv_standard"  // 基底 1: 标准赛璐璐动画原画
	IDAnimeTVGhibli    BuiltinID = "anime_tv_ghibli"    // 基底 2: 吉卜力剧场版

	// 第二类：黑白 / 彩漫少年
	IDShonenJump       BuiltinID = "shonen_jump"        // 基底 3: Jump 彩漫
	IDShojoRomance     BuiltinID = "shojo_romance"      // 基底 4: 少女漫画

	// 第三类：韩式条漫
	IDKoreanModern     BuiltinID = "korean_modern"      // 基底 5: 韩式薄涂
	IDKoreanPainterly  BuiltinID = "korean_painterly"   // 基底 6: 韩漫厚涂写实

	// 第四类：国风
	IDGuofeng2D        BuiltinID = "guofeng_2d"         // 基底 7: 国产古风二维动画
	IDGuofengInk       BuiltinID = "guofeng_ink"        // 基底 8: 国风水墨彩漫

	// 第五类：复古 / 影视
	IDRetroOVA         BuiltinID = "retro_ova"          // 基底 9: 90 年代 OVA
	IDCinematicRealistic BuiltinID = "cinematic_realistic" // 基底 10: 电影感写实

	// 第六类：扁平 / Q 版
	IDFlatIllustration BuiltinID = "flat_illustration"  // 基底 11: 扁平日系插漫
	IDQChibi           BuiltinID = "q版_chibi"          // 基底 12: Q 版卡通

	// 第七类：真人写实
	IDRealisticCostume BuiltinID = "realistic_costume_drama" // 基底 13: 古装剧真人
)

// AllBuiltinIDs is the closed set of baseline ids the registry
// knows about at init() time. User-added baselines are merged
// at runtime via Register().
var AllBuiltinIDs = []BuiltinID{
	IDAnimeTVStandard, IDAnimeTVGhibli,
	IDShonenJump, IDShojoRomance,
	IDKoreanModern, IDKoreanPainterly,
	IDGuofeng2D, IDGuofengInk,
	IDRetroOVA, IDCinematicRealistic,
	IDFlatIllustration, IDQChibi,
	IDRealisticCostume,
}

// GlobalSuffix is the mandatory tail every prompt must end with.
// It enforces the cross-baseline invariants from
// visual_style_unification_strategy.md: 8K sharpening, slight
// film grain, no 3D-render feel, no photorealistic feel, character
// edges blended with background, no rotoscope cutout feel.
const GlobalSuffix = "统一画面锐化程度，统一轻微胶片颗粒，统一渲染精度，无3D建模质感，无照片写实质感，笔触统一，色彩全局协调，人物边缘融合背景，无抠图分层割裂感，高清8K漫画原画"

// GlobalNegative is the optional anti-conflict tail. Workflow
// stages append it to negative_prompt when present.
const GlobalNegative = "3d, render, photorealistic, 写实照片，厚重油画笔触，杂乱线条，色差，人物与背景分层，边缘发白，强烈明暗割裂，多种画风混合，模糊轮廓，粗糙噪点，印刷失真"

// Baseline is one row in the art-matrix. It carries everything
// needed to build a prompt for any of the 7 asset types.
type Baseline struct {
	ID                string   `json:"id"`                  // "anime_tv_standard"
	DisplayName       string   `json:"display_name"`        // "标准赛璐璐动画原画"
	Family            string   `json:"family"`              // "anime_tv"
	Description       string   `json:"description"`         // human-readable one-liner
	Prefix            string   `json:"prefix"`              // the long style prefix
	CoreFeatures      []string `json:"core_features"`       // 4 features
	NegativePrompt    string   `json:"negative_prompt"`     // baseline-specific
	SceneSupplement   string   `json:"scene_supplement"`    // for scene-type assets
	Genres            []string `json:"genres"`              // suitable genres
	Origin            string   `json:"origin"`              // "builtin" or "user"
	CreatedAtUnixMs   int64    `json:"created_at_unix_ms"`
}

// AssetType is the asset-class column of the art-matrix.
type AssetType string

const (
	AssetCharacter  AssetType = "character"   // 角色设定
	AssetScene      AssetType = "scene"       // 场景关键视觉
	AssetProp       AssetType = "prop"        // 道具关键视觉
	AssetStoryboard AssetType = "storyboard"  // 六格综合故事板
	AssetShot       AssetType = "shot"        // 单镜头图(9 镜模板)
	AssetVideo      AssetType = "video"       // 视频 prompt(影响运镜/调性)
	AssetSubtitle   AssetType = "subtitle"    // 字幕样式(影响字体/排版)
)

// AllAssetTypes is the closed set of asset columns.
var AllAssetTypes = []AssetType{
	AssetCharacter, AssetScene, AssetProp,
	AssetStoryboard, AssetShot, AssetVideo, AssetSubtitle,
}

// Builtins returns the 13 hardcoded baselines. The Prefix / Negative /
// SceneSupplement values are the v4.0.22 spec verbatim, with the
// family/display_name added for the v5 picker UI.
//
// The spec text itself is unchanged; we ship a copy that the
// workflow stage can read without doing JSON parsing on the disk
// file (which would have been the v4 approach). When the v4 spec
// is updated upstream, the corresponding entries here are
// updated; we keep them in sync via ../../docs/style-spec-changelog.md.
func Builtins() []Baseline {
	return []Baseline{
		// 基底 1
		{
			ID: string(IDAnimeTVStandard), DisplayName: "标准赛璐璐动画原画", Family: "anime_tv",
			Description: "日系 2D 电视动画正统赛璐璐平涂基底，适配日常、青春、轻奇幻短篇漫剧",
			Prefix: "日系TV动画原画，干净赛璐璐平涂上色，均匀统一黑色轮廓线，线条粗细一致，无杂乱手绘毛刺，二分阴影干净利落，低渐变过渡，柔和漫射环境光，统一柔和软阴影，统一高通透马卡龙色彩，画面无厚重肌理，统一动画摄影渲染，轻微空气透视，统一色彩饱和度，无写实纹理，动画赛璐璐美术规范，统一淡网点纸纹理，镜头柔和虚化，整体色调统一协调，人物光影可自然融入动画场景，无抠图分层割裂感",
			CoreFeatures:    []string{"漫射软光", "平涂材质", "马卡龙色彩", "动画渲染"},
			NegativePrompt:  "写实真人，照片，3D渲染，厚涂油画，杂乱手绘笔触，强烈硬明暗，塑料质感，胶片颗粒过重，多种画风混合，粗糙线条，高饱和暗沉色彩，真实布料皮肤肌理",
			SceneSupplement: "同款赛璐璐上色逻辑，统一粗细轮廓线，柔和漫射天光，环境色淡反光，低饱和度马卡龙配色，统一动画网点纹理，光影二分逻辑和人物完全匹配",
			Genres:          []string{"校园", "奇幻", "日常", "轻小说", "青春"},
			Origin:          "builtin",
		},
		// 基底 2
		{
			ID: string(IDAnimeTVGhibli), DisplayName: "吉卜力剧场版精致动画", Family: "anime_tv",
			Description: "日式手绘剧场动画水彩赛璐璐结合基底，治愈、奇幻、田园古风",
			Prefix: "吉卜力剧场动画美术，细腻赛璐璐分层上色，柔和渐变阴影，清晰但柔和轮廓线，自然环境反光，通透水彩质感基底，统一暖调漫射天光，画面细腻层次丰富，统一淡胶片动画颗粒，低对比度柔和光影，环境色均匀反射人物皮肤，全局统一水彩上色逻辑，柔和景深，清新统一配色体系，手绘柔和笔触，整体画面温润通透，人物与环境色调完全融合",
			CoreFeatures:    []string{"暖调漫射", "水彩材质", "清雅色彩", "胶片渲染"},
			NegativePrompt:  "真人写实，硬轮廓黑线，高对比硬阴影，卡通Q版，塑料质感，厚重油画，暗沉灰调，清晰布料物理纹理，赛璐璐纯色块无渐变",
			SceneSupplement: "水彩淡晕染环境，暖调柔和天光，低饱和清新配色，统一手绘柔和笔触，远景空气雾感，环境反光包裹人物，阴影渐变逻辑和人物统一",
			Genres:          []string{"治愈", "奇幻", "田园", "古风", "自然"},
			Origin:          "builtin",
		},
		// 基底 3
		{
			ID: string(IDShonenJump), DisplayName: "周刊少年 Jump 彩漫", Family: "shonen",
			Description: "日式少年热血印刷漫画基底，战斗、冒险、玄幻长篇漫剧",
			Prefix: "日式少年Jump彩色漫画，清晰硬朗钢笔轮廓线，网点纸分层阴影，统一排线密度，高分明暗二分，干净色块填充，高对比漫画光影，硬边缘阴影，统一高饱和漫画配色，印刷漫画纸张质感，轻微纸质纹理，统一线条粗细标准，人物与场景共用一套排线逻辑，强烈定向主光源，清晰轮廓无模糊，标准少年漫画美术规范，动态张力线条，画面层次靠网点区分，无柔和渐变模糊阴影",
			CoreFeatures:    []string{"硬主光", "钢笔材质", "高饱色", "网点渲染"},
			NegativePrompt:  "真人写实，动画平涂渐变，柔和软阴影，胶片颗粒，水彩晕染，低饱和莫兰迪，3D建模，细腻皮肤布料肌理，模糊轮廓线",
			SceneSupplement: "同款钢笔硬轮廓，统一网点排线密度，强定向主光源，高饱和鲜明配色，印刷纸张纹理，硬边缘阴影，场景明暗二分规则与人物统一",
			Genres:          []string{"热血", "冒险", "战斗", "玄幻", "长篇"},
			Origin:          "builtin",
		},
		// 基底 4
		{
			ID: string(IDShojoRomance), DisplayName: "日系少女漫画", Family: "shonen",
			Description: "柔和少女向彩色漫画基底，言情、古风甜宠、治愈短片",
			Prefix: "日系少女漫画，纤细柔和钢笔线条，圆润轮廓，淡渐变腮红与阴影，低对比度柔光，统一通透马卡龙淡色，细腻渐变网点，柔和漫反射环境光，画面干净温柔，低颗粒细腻纸张质感，统一柔化阴影边缘，全局低饱和度温柔色调，浅淡环境反光，无强烈硬阴影，画面留白柔和，细腻渐变上色，氛围感柔光包裹人物",
			CoreFeatures:    []string{"全方位漫射柔光", "纤细钢笔材质", "温柔马卡龙", "少女印刷"},
			NegativePrompt:  "硬朗粗线条，高对比硬阴影，少年漫画网点，写实真人，暗沉灰调，厚重油画，3D渲染，高饱和浓烈色彩，锋利明暗交界",
			SceneSupplement: "纤细圆润轮廓线条，淡渐变网点，全方位漫射柔光，低饱和温柔马卡龙配色，浅淡环境反光，阴影柔化处理，画面柔和留白",
			Genres:          []string{"甜宠", "古言", "治愈", "言情", "少女"},
			Origin:          "builtin",
		},
		// 基底 5
		{
			ID: string(IDKoreanModern), DisplayName: "标准韩式薄涂条漫", Family: "korean",
			Description: "现代网络韩漫薄厚涂结合基底，都市、甜宠、玄幻短视频漫剧",
			Prefix: "韩式网络彩色条漫，细腻薄厚涂结合，柔和模糊弱化轮廓线，渐变柔和阴影，统一环境色反光，细腻皮肤通透渲染，统一胶片柔光滤镜，中等色彩饱和度，统一画面细腻肌理，轻微柔和胶片颗粒，柔和景深虚化，全局统一冷暖色调平衡，人物阴影匹配场景光源，平滑上色无明显生硬笔触，现代商业条漫美术规范，人物边缘柔和融入背景，无强烈黑白轮廓线",
			CoreFeatures:    []string{"三点柔光", "薄涂材质", "高级灰色彩", "数字板绘"},
			NegativePrompt:  "粗黑轮廓线，赛璐璐纯色平涂，少年漫画网点，写实真人照片，高对比硬阴影，厚重油画堆叠笔触，Q版卡通，暗沉单一灰调，印刷纸张纹理",
			SceneSupplement: "薄厚涂渐变上色，柔和无硬轮廓，电影三点柔光，统一胶片颗粒，冷暖平衡色调，环境色柔和反光，景深虚化逻辑和人物统一",
			Genres:          []string{"都市", "甜宠", "玄幻", "短视频", "现代"},
			Origin:          "builtin",
		},
		// 基底 6
		{
			ID: string(IDKoreanPainterly), DisplayName: "韩漫厚涂写实", Family: "korean",
			Description: "韩式油画级厚涂写实条漫基底，权谋、仙侠、大女主史诗漫剧",
			Prefix: "韩式厚涂写实彩色漫画，细腻油画级薄涂笔触，丰富多层明暗层次，精准环境反光，柔和弱化轮廓黑线，统一电影级侧光光影，低饱和高级灰调色，画面细腻胶片颗粒质感，强空气透视，人物与场景光影分层标准统一，布料、金属、皮肤统一厚重材质渲染逻辑，明暗层次丰富深邃，氛围感暗调柔光，全局色调统一沉稳高级",
			CoreFeatures:    []string{"戏剧化侧光", "油画材质", "高级灰", "数字厚涂"},
			NegativePrompt:  "赛璐璐平涂，粗黑轮廓线，少女漫画淡网点，高饱和亮色，卡通Q版，动画二分阴影，印刷纸张纹理，通透浅马卡龙色系",
			SceneSupplement: "多层厚涂明暗层次，电影戏剧侧光，低饱和高级灰暗调，强空气透视，统一油画笔触质感，环境反光深邃柔和，暗部胶片颗粒与人物匹配",
			Genres:          []string{"权谋", "仙侠", "大女主", "史诗", "暗调"},
			Origin:          "builtin",
		},
		// 基底 7
		{
			ID: string(IDGuofeng2D), DisplayName: "二次元国风二维动画", Family: "guofeng",
			Description: "国产古风二维动画赛璐璐水墨淡染基底，仙侠、古言、武侠国漫短剧",
			Prefix: "国产古风二维动画，中式赛璐璐结合淡水墨晕染，流畅统一毛笔质感轮廓线条，淡墨渐变阴影，通透水彩淡彩质感，统一低饱和国风莫兰迪配色，柔和漫射天光，水墨淡晕染环境反光，画面干净雅致，统一宣纸细微肌理，柔和低对比光影，古风动画统一渲染体系，衣物带淡水墨环境反光，线条温润无锋利硬边，整体画面清雅协调",
			CoreFeatures:    []string{"漫射天光", "毛笔材质", "国风莫兰迪", "国产动画"},
			NegativePrompt:  "日系硬朗钢笔线条，少年漫画网点，高饱和艳丽仙侠色，写实真人，厚涂油画，强对比硬阴影，粗黑锋利轮廓线，塑料卡通质感",
			SceneSupplement: "毛笔温润轮廓，淡水墨晕染，宣纸细微肌理，低饱和国风莫兰迪配色，柔和漫射天光，淡墨渐变阴影，环境水墨反光匹配人物衣物",
			Genres:          []string{"古风仙侠", "古言", "武侠", "国漫"},
			Origin:          "builtin",
		},
		// 基底 8
		{
			ID: string(IDGuofengInk), DisplayName: "国风条漫水墨彩漫", Family: "guofeng",
			Description: "新中式水墨彩色条漫基底，古风言情、仙侠治愈短篇漫剧",
			Prefix: "新中式水墨彩漫，细腻钢笔线条搭配淡墨晕染，渐变水墨阴影，统一淡彩上色逻辑，柔和环境天光，低对比度淡雅色调，宣纸肌理基底，统一留白构图逻辑，人物衣物带淡水墨反光，全局统一水墨晕染笔触，无浓烈厚重纯色块，画面留白雅致，柔和雾感空气透视，水墨淡彩氛围感，统一国画色彩体系",
			CoreFeatures:    []string{"漫射柔光", "水墨材质", "淡雅国画色", "数字水墨"},
			NegativePrompt:  "赛璐璐纯色平涂，高饱和亮色，韩式厚涂油画，写实真人硬光影，粗黑轮廓，少年漫画网点，浓烈明暗对比，塑料卡通质感",
			SceneSupplement: "水墨淡彩晕染，宣纸肌理，国画留白构图，低饱和淡雅国画配色，漫射柔和天光，淡墨渐变阴影，环境水墨雾感反光",
			Genres:          []string{"古风言情", "仙侠治愈", "短篇", "国画风"},
			Origin:          "builtin",
		},
		// 基底 9
		{
			ID: string(IDRetroOVA), DisplayName: "90 年代复古 OVA 老动画", Family: "retro",
			Description: "复古旧动画胶片基底，年代、悬疑、暗黑、怀旧向漫剧",
			Prefix: "90年代复古日系OVA动画，轻微胶片噪点颗粒，复古褪色低饱和色调，粗实均匀黑色轮廓线，复古赛璐璐上色，高对比度硬阴影，复古暖黄环境反光，胶片漏光柔光，统一旧动画摄影质感，轻微色彩色散，全局复古暖棕调色统一，暗部偏暖棕基底，复古印刷动画颗粒，画面带有年代褪色质感，人物光影匹配复古胶片色调",
			CoreFeatures:    []string{"高对比硬阴影", "粗轮廓材质", "褪色暖棕", "老胶片渲染"},
			NegativePrompt:  "现代高清动画，通透马卡龙色系，薄涂韩漫，写实真人照片，细腻无颗粒画面，冷调清透色调，水墨淡染，柔和渐变软阴影",
			SceneSupplement: "复古90年代OVA动画，暖黄褪色胶片色调，粗实统一轮廓线，胶片噪点颗粒，高对比硬阴影，暖棕环境反光，轻微色彩色散，复古漏光柔光",
			Genres:          []string{"年代", "悬疑", "暗黑", "怀旧", "复古"},
			Origin:          "builtin",
		},
		// 基底 10
		{
			ID: string(IDCinematicRealistic), DisplayName: "电影感写实影视漫", Family: "cinematic",
			Description: "影视分镜写实薄涂漫画基底，现实悬疑、权谋、年代漫剧",
			Prefix: "影视分镜写实漫画，半写实薄涂绘画，柔和无明显轮廓线，电影三点布光体系，统一柔和环境反光，低饱和写实色调，细腻胶片颗粒，大景深虚化，明暗层次丰富，统一环境漫反射逻辑，人像与场景共享电影光影标准，克制饱和度，高级灰画面基底，画面偏向真人电影分镜质感，无卡通漫画线条，厚重真实材质层次",
			CoreFeatures:    []string{"三点布光", "半写实材质", "高级灰写实", "电影分镜"},
			NegativePrompt:  "动漫粗黑轮廓，赛璐璐平涂，少年漫画网点，高饱和马卡龙，Q版卡通，复古泛黄胶片，水墨晕染，夸张漫画张力线条",
			SceneSupplement: "电影三点布光，低饱和高级灰写实色调，细腻胶片颗粒，大景深虚化，多层丰富明暗层次，环境漫反射柔光，材质写实渲染逻辑与人物统一",
			Genres:          []string{"悬疑", "现实", "权谋", "年代", "影视"},
			Origin:          "builtin",
		},
		// 基底 11
		{
			ID: string(IDFlatIllustration), DisplayName: "扁平日系插漫", Family: "flat",
			Description: "极简扁平二次元插画基底，短视频治愈、轻科普、日常甜宠短漫",
			Prefix: "扁平化二次元插画，无渐变纯色平涂，极简均匀细轮廓线，单一色块阴影，零复杂肌理，高通透干净色彩，统一柔和漫射光，无复杂明暗层次，简约统一上色规则，低颗粒干净画面，马卡龙统一配色，极简线条美术规范，画面干净无多余纹理，柔和浅淡单一阴影，人物与场景统一扁平色块逻辑",
			CoreFeatures:    []string{"单层漫射", "平涂材质", "干净马卡龙", "矢量扁平"},
			NegativePrompt:  "厚涂渐变，多层明暗，胶片颗粒，写实真人，3D渲染，水墨晕染，网点纸，厚重油画笔触，丰富材质肌理，大景深虚化",
			SceneSupplement: "纯色扁平平涂，超细统一轮廓线，单一色块浅阴影，通透马卡龙纯色，无复杂肌理，极简线条，单层漫射柔光，无渐变明暗层次",
			Genres:          []string{"短视频", "治愈", "轻科普", "日常", "短漫"},
			Origin:          "builtin",
		},
		// 基底 12
		{
			ID: string(IDQChibi), DisplayName: "Q 版卡通", Family: "q版",
			Description: "圆润 Q 版卡通漫画基底，搞笑、治愈、儿童向短漫",
			Prefix: "Q版卡通漫画，圆润统一粗轮廓线，纯色平涂，柔和圆角阴影，高饱和明快配色，无复杂纹理，统一柔光漫反射，简约二分光影，全局统一卡通上色逻辑，低对比度柔和画面，干净无噪点，所有物体圆角造型，柔和单一色块阴影，人物与场景统一圆润卡通造型规范",
			CoreFeatures:    []string{"漫射柔光", "圆角材质", "明快马卡龙", "卡通矢量"},
			NegativePrompt:  "写实真人，写实布料皮肤肌理，尖锐棱角线条，多层渐变厚涂，胶片颗粒，水墨晕染，电影复杂三点光影，网点纸漫画",
			SceneSupplement: "全圆角卡通造型，圆润粗轮廓线，纯色平涂圆角阴影，高饱和明快马卡龙配色，全方位漫射柔光，无尖角物体，简约二分卡通光影",
			Genres:          []string{"搞笑", "治愈", "儿童", "Q版", "短漫"},
			Origin:          "builtin",
		},
		// 基底 13 — yujian_yihuafei 当前用
		{
			ID: string(IDRealisticCostume), DisplayName: "古装剧真人摄影级写实国风", Family: "realistic",
			Description: "影视写实古风棚拍角色设定基底,古装剧真人摄影级写实国风,完全无二次元手绘线条,适配写实仙侠、古言真人漫剧、虚拟人、短剧分镜",
			Prefix: "影视古装剧定妆人像，超写实真人摄影，柔和均匀影棚漫射柔光，低对比度软阴影，真实物理材质渲染，粗麻汉服清晰布料肌理，玉石通透温润反光，根根分明写实长发，细腻真实皮肤纹理，面部细微伤痕质感，低饱和大地灰褐色莫兰迪统一色调，柔和环境漫反射，轻微细腻胶片颗粒，8K超清电影级渲染，质朴宗门弟子古风服饰，中式写实仙侠，统一柔和全局光源，人物光影可自然融入古风写实场景，无割裂抠图感，画面干净柔和，克制饱和度，高级灰氛围感，统一写实人像渲染逻辑",
			CoreFeatures:    []string{"影棚柔光", "物理材质", "低饱和莫兰迪", "影视工业"},
			NegativePrompt:  "二次元，动漫，赛璐璐平涂，黑色轮廓线，漫画，手绘笔触，网点纸，卡通，Q版，3D卡通，高饱和艳丽色彩，塑料假质感，夸张五官，油画厚涂，强烈硬阴影，多种画风混杂，线条粗糙，水彩晕染",
			SceneSupplement: "同色系灰褐色低饱和古风场景，柔和漫射天光，环境反光为暖灰调，真实古风木质/石材布料材质，统一电影胶片颗粒，光影柔和无强烈明暗，环境色反射匹配人物肤色衣物，整体色调与人物设定完全统一",
			Genres:          []string{"写实仙侠", "古言真人", "虚拟人", "短剧分镜", "国产3D仙侠番剧"},
			Origin:          "builtin",
		},
	}
}
