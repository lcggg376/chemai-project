const routes=[
 {tab:'create',paths:['/workbench']},
 {tab:'bank',paths:['/exam-banks']},
 {tab:'diagnosis',paths:['/diagnosis']},
 {tab:'practice',paths:['/practice/manage','/practice'],prefix:'/practice/'},
 {tab:'wrong',paths:['/wrong'],prefix:'/wrong/'},
 {tab:'review',paths:['/review']},
 {tab:'dashboard',paths:['/dashboard']},
 {tab:'warnings',paths:['/warnings']},
 {tab:'ocr',paths:['/ocr-grading','/ocr','/ocr/grading']},
 {tab:'notifications',paths:['/notifications']},
 {tab:'chat',paths:['/teacher/chat']},
]

export function workbenchTab(input,state){
 const url=new URL(input,'https://workbench.local')
 const path=url.pathname
 if(path==='/workbench'&&['past','exams'].includes(url.searchParams.get('view')))return url.searchParams.get('view')
 const route=routes.find(row=>row.paths.includes(path)||row.prefix&&path.startsWith(row.prefix))
 return route?.tab==='create'||!route?state?.tab==='history'?'history':'create':route.tab
}

export function workbenchURL(tab,role='teacher'){
 if(['past','exams'].includes(tab))return '/workbench?view='+tab
 if(tab==='practice'&&role!=='teacher')return '/practice'
 return (routes.find(row=>row.tab===tab)||routes[0]).paths[0]
}
