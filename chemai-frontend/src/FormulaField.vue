<script setup>
import {ref,useId} from 'vue'
import {render} from './formula.js'
const props=defineProps({modelValue:{type:String,default:''},label:String,rows:{type:[Number,String],default:3},maxlength:{type:[Number,String],default:20000},placeholder:String,required:Boolean,disabled:Boolean,initialEditing:Boolean})
const emit=defineEmits(['update:modelValue','dirty'])
const editing=ref(props.initialEditing||!props.modelValue),id=useId()
function update(event){emit('update:modelValue',event.target.value);emit('dirty')}
</script>
<template>
 <div class="formula-field">
  <div class="formula-field-heading"><label :for="id">{{label}}<em v-if="required"> *</em></label><button type="button" class="text-button" :disabled="disabled" :aria-expanded="editing" @click="editing=!editing">{{editing?'完成编辑':'编辑文字 / 公式'}}</button></div>
  <template v-if="editing"><textarea :id="id" :aria-label="label" :value="modelValue" :rows="rows" :maxlength="maxlength" :placeholder="placeholder" :required="required" :disabled="disabled" @input="update"></textarea><p class="formula-edit-hint">编辑公式时可使用 LaTeX；下方实时显示效果。</p></template>
  <div v-if="modelValue" class="formula-text formula-field-preview" v-html="render(modelValue)"></div>
  <p v-else-if="!editing" class="muted">尚未填写，点击“编辑文字 / 公式”补充。</p>
 </div>
</template>
<style scoped>
.formula-field{min-width:0;margin:14px 0}.formula-field-heading{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:10px}.formula-field-heading label{margin:0}.formula-field textarea{width:100%;box-sizing:border-box}.formula-field-preview{white-space:pre-wrap;line-height:1.9;overflow-wrap:anywhere;overflow-x:auto}.formula-edit-hint{font-size:12px;color:#6b7280;margin:8px 0}.formula-field em{color:#b43c28}
</style>
