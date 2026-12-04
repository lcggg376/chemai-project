<script setup>
import {computed,ref} from 'vue'
import QuestionVisuals from './QuestionVisuals.vue'
import QuestionOptions from './QuestionOptions.vue'
import FormulaField from './FormulaField.vue'
const model=defineModel({type:Object,required:true})
defineProps({disabled:Boolean,api:Function,imageEditable:Boolean,fieldOrigins:Object,savedStem:String})
const emit=defineEmits(['dirty','edit-images'])
const editing=ref(false)
const tags=computed({get:()=>model.value.knowledge_points?.join('，')||'',set:value=>{model.value.knowledge_points=value.split(/[,，、\n]/).map(x=>x.trim()).filter(Boolean)}})
</script>
<template>
  <fieldset :disabled="disabled" class="ocr-question-fields" @input="emit('dirty')" @change="emit('dirty')">
    <div class="content-heading"><h3>题目内容</h3><button type="button" class="text-button" :aria-expanded="editing" @click="editing=!editing">{{editing?'返回题目效果':'修改题干 / 选项'}}</button></div>
    <div v-if="!editing" class="question-reading">
      <QuestionVisuals :stem="model.content||'尚未提取到题干，请点击右上方修改。'" :inline-illustrations="model.question_type!=='choice'&&(savedStem===undefined||model.content===savedStem)" :content="model.visual_content" :api="api" slot="content"/>
      <QuestionOptions v-if="model.question_type==='choice'" :options="model.options" :content="model.visual_content" :api="api"/>
    </div>
    <button v-if="imageEditable&&!editing" type="button" class="text-button image-edit-link" @click="emit('edit-images')">图片不对或缺图？调整这道题的图片</button>
    <div v-if="editing" class="content-editing">
      <p class="muted small">这里只修改识别错的文字。公式可使用 $H_{2}O$；下方会实时显示修改效果。</p>
      <FormulaField v-model="model.content" label="题干" rows="4" :disabled="disabled" initial-editing @dirty="emit('dirty')"/>
      <div v-if="model.question_type==='choice'" class="ocr-options option-edit-fields"><FormulaField v-for="(_,i) in model.options" :key="i" v-model="model.options[i]" :label="'选项 '+'ABCD'[i]" rows="3" maxlength="3000" :disabled="disabled" initial-editing @dirty="emit('dirty')"/></div>
    </div>
    <div class="answer-fields"><h3>补齐入库信息</h3><p class="muted small">答案、解析优先采用原文；知识点自动补全后可修改。</p>
      <div class="ocr-options"><div><label v-if="model.question_type==='choice'">标准答案 <span v-if="!model.answer" class="missing">待填写</span><select v-model="model.answer"><option value="">请选择正确选项</option><option v-for="s in 'ABCD'" :key="s" :value="s">{{s}}</option></select></label><FormulaField v-else v-model="model.answer" label="标准答案" rows="2" :disabled="disabled" @dirty="emit('dirty')"/></div><label>知识点 <span v-if="fieldOrigins?.knowledge_points==='inferred'" class="muted small">自动补全</span> <span v-if="!model.knowledge_points?.length" class="missing">待填写</span><input v-model="tags" placeholder="如：化学式、物质的性质"></label></div>
    </div>
    <details class="optional-fields"><summary>解析、题型与难度（可选调整）</summary><FormulaField v-model="model.analysis" label="解析 / 评分依据" rows="3" :disabled="disabled" @dirty="emit('dirty')"/><div class="ocr-options"><label>题型<select v-model="model.question_type"><option value="choice">单选</option><option value="fill_blank">填空</option><option value="calculation">计算</option><option value="experiment">实验</option></select></label><label>难度<select v-model="model.difficulty"><option value="easy">基础</option><option value="medium">中等</option><option value="hard">提高</option></select></label></div></details>
  </fieldset>
</template>
<style scoped>
.ocr-question-fields{border:0;padding:0;margin:0;display:grid;gap:14px;min-width:0}.content-heading{display:flex;align-items:center;justify-content:space-between;gap:12px}.content-heading h3,.answer-fields h3{margin:0;font-size:15px}.content-heading button{white-space:nowrap}.question-reading{min-width:0;line-height:1.8;overflow-wrap:anywhere}.answer-fields,.optional-fields{border-top:1px solid #e0e4e7;padding-top:14px}.ocr-options{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.option-edit-fields{grid-template-columns:1fr}.missing{color:#b43c28;font-size:12px}.content-editing textarea{width:100%}.optional-fields summary{cursor:pointer;color:#6b7280}@media(max-width:600px){.ocr-options{grid-template-columns:1fr}.content-heading{align-items:flex-start}}
</style>
