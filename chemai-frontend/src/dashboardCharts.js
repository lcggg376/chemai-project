// Explicit components keep Chart.js in its own lazy bundle.
let library
export async function createDashboardChart(canvas, config, isCurrent = () => true) {
  library ||= import('chart.js').then(m => {
    m.Chart.register(m.BarController,m.BarElement,m.LineController,m.LineElement,m.PointElement,
      m.DoughnutController,m.ArcElement,m.CategoryScale,m.LinearScale,m.Tooltip,m.Legend)
    return m.Chart
  }).catch(error => { library = null; throw error })
  const Chart = await library
  if (!isCurrent()) return null
  return new Chart(canvas,config)
}
export function chartConfig(type, labels, values, title) {
  return {type,data:{labels,datasets:[{label:title,data:values,
    backgroundColor:type==='doughnut'?['#002147','#0d7377','#d4a574','#6b7280']:'#002147',
    borderColor:'#002147',borderWidth:1,pointRadius:3}]},
    options:{responsive:true,maintainAspectRatio:false,animation:false,
      plugins:{legend:{display:type==='doughnut'}},
      ...(type==='doughnut'?{}:{scales:{y:{min:0,max:100,ticks:{callback:v=>v+'%'}}}})}}
}
