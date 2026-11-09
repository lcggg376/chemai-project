<script setup>
import {computed} from 'vue'
const model=defineModel({type:Object,required:true})
defineProps({disabled:Boolean})
const emit=defineEmits(['dirty'])
const tags=computed({get:()=>model.value.knowledge_points?.join('，')||'',set:value=>{model.value.knowledge_points=value.split(/[,，、\n]/).map(x=>x.trim()).filter(Boolean)}})
</script>
<template>
  <fieldset :disabled="disabled" class="ocr-question-fields" @input="emit('dirty')" @change="emit('dirty')">
    <label>题型<select v-model="model.question_type"><option value="choice">单选</option><option value="fill_blank">填空</option><option value="calculation">计算</option><option value="experiment">实验</option></select></label>
    <label>题干<textarea v-model="model.content" rows="3" maxlength="20000" placeholder="核对原卷，填写完整题干"></textarea></label>
    <div v-if="model.question_type==='choice'" class="ocr-options"><label v-for="(_,i) in model.options" :key="i">选项 {{'ABCD'[i]}}<input v-model="model.options[i]" maxlength="3000"></label></div>
    <label>标准答案<input v-model="model.answer" maxlength="20000" :placeholder="model.question_type==='choice'?'A / B / C / D':'原卷没有答案时，请人工补充'"></label>
    <label>解析 / 评分依据<textarea v-model="model.analysis" rows="2" maxlength="20000"></textarea></label>
    <div class="ocr-options"><label>知识点<input v-model="tags" placeholder="用逗号分隔"></label><label>难度<select v-model="model.difficulty"><option value="easy">基础</option><option value="medium">中等</option><option value="hard">提高</option></select></label></div>
  </fieldset>
</template>
<style scoped>.ocr-question-fields{border:0;padding:0;margin:0;display:grid;gap:12px;min-width:0}.ocr-options{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}@media(max-width:600px){.ocr-options{grid-template-columns:1fr}}</style>
