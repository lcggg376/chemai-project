<script setup>
import {ref,watch,onMounted,onBeforeUnmount} from 'vue'
import {createDashboardChart,chartConfig} from './dashboardCharts.js'
const props=defineProps({type:{default:'bar'},labels:{default:()=>[]},values:{default:()=>[]},title:{default:''}})
const canvas=ref(null),error=ref('')
let chart,version=0,alive=false
async function draw(){
  const current=++version
  chart?.destroy();chart=null;error.value=''
  if(!alive||!canvas.value||!props.values.length)return
  // Wait for the lazy library before constructing. Never construct onto a
  // detached canvas or over a newer instance after a source switch.
  try{
    const config=chartConfig(props.type,[...props.labels],[...props.values],props.title)
    const instance=await createDashboardChart(canvas.value,config,()=>current===version&&alive)
    if(current!==version||!alive){instance?.destroy();return}
    chart=instance
  }catch(e){if(current===version&&alive)error.value='图表加载失败，可查看下方数据表或重试。'}
}
watch(()=>[props.type,props.labels,props.values],draw,{deep:true,flush:'post'})
onMounted(()=>{alive=true;draw()})
onBeforeUnmount(()=>{alive=false;++version;chart?.destroy()})
</script>
<template>
  <figure class="dashboard-chart" :class="{'is-empty':!values.length}">
    <div v-if="values.length" class="chart-canvas"><canvas ref="canvas" role="img" :aria-label="title+'，等价数据见下表'"></canvas></div>
    <p v-else class="muted">请先积累正式学习结果，再查看{{title}}。</p>
    <p v-if="error" class="error" role="alert">{{error}} <button class="text-button" @click="draw">重试图表</button></p>
    <details v-if="values.length"><summary>查看{{title}}数据表</summary><table><thead><tr><th>项目</th><th>数值</th></tr></thead><tbody><tr v-for="(label,i) in labels" :key="label"><th>{{label}}</th><td>{{values[i]?.toFixed(1)}}%</td></tr></tbody></table></details>
  </figure>
</template>
<style scoped>
.dashboard-chart{margin:0;min-width:0}.chart-canvas{height:220px;position:relative;max-width:100%;overflow:hidden}.chart-canvas canvas{max-width:100%}.dashboard-chart table{width:100%;border-collapse:collapse}.dashboard-chart th,.dashboard-chart td{text-align:left;padding:8px;border-bottom:1px solid #e5e7eb}.dashboard-chart summary{cursor:pointer;margin-top:10px;font-size:11px;color:#6b7280}.dashboard-chart.is-empty{padding:8px 0}.dashboard-chart.is-empty>p{font-size:12px;line-height:1.8}.dashboard-chart details{font-size:12px}.dashboard-chart details table{margin-top:8px}
</style>
