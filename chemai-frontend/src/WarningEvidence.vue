<script setup>
defineProps({data:{type:Object,required:true}})
const percent=v=>v==null?'不适用':(v*100).toFixed(1)+'%'
const time=v=>v?new Date(v).toLocaleString('zh-CN',{hour12:false}):'尚未作答'
</script>
<template>
  <div class="warning-evidence"><p>{{data.active?'满足此项规则':'当前不满足此项规则'}} · 检查时间 {{time(data.checked_at)}}</p><p v-if="data.elapsed_hours!=null">距最近作答 {{Math.floor(data.elapsed_hours/24)}} 天；提醒阈值为连续3天。<br>最近作答：{{time(data.last_answer_at)}}<span v-if="!data.last_answer_at">（从建档时间 {{time(data.baseline_at)}} 起计算）</span></p><p v-if="data.drop_rate!=null">两场考试相对下降 {{percent(data.drop_rate)}}；达到10%警告，达到20%紧急。</p><p v-if="data.error_rate!=null">错{{data.error_count}}／共{{data.sample_count}}题 · 错题率{{percent(data.error_rate)}}；达到50%提示，达到70%警告，无最低题量限制。</p><p v-if="data.strict_below">两场考试须均严格低于60%，满60%不触发。</p><ul><li v-for="exam in data.records||[]" :key="exam.key">{{exam.title}} · {{time(exam.time)}}<br>{{exam.earned}}／{{exam.possible}}分，得分率{{percent(exam.score_rate)}}</li></ul><p v-if="data.insufficient_reason" class="muted">{{data.insufficient_reason}}</p></div>
</template>
<style scoped>.warning-evidence{background:#faf8f5;padding:12px;border-radius:8px;font-size:13px;line-height:1.7}.warning-evidence li{margin:8px 0}</style>
