export const sections={series:{name:'系列',size:8},prefix:{name:'番号前缀',size:8},year:{name:'发行年份',size:14}};
export function catalogue(data){
 const year=data.years.map(([value,count])=>({value,count,name:value?String(value):'年份未标注'}));
 year.sort((a,b)=>(a.value||Infinity)-(b.value||Infinity));
 const prefix=data.prefixes.map(([value,count])=>({value,count,name:value}));
 const series=data.series.map(({original,zh,count})=>({
  value:original,count,name:zh||original||'未标注系列',ja:zh&&zh!==original?original:''
 }));
 series.sort((a,b)=>Number(!a.value)-Number(!b.value));
 return {series,prefix,year};
}

export function pageOf(items,key,page){
 const size=sections[key].size,pages=Math.max(1,Math.ceil(items.length/size));
 const current=Math.max(1,Math.min(pages,page));
 return {items:items.slice((current-1)*size,current*size),page:current,pages};
}

// The zero category stays separate. All pages use the same vertical scale.
export function columns(items,peak){
 const spacing=Math.min(1.31,14.21/Math.max(items.length,1));
 return items.map((entry,i)=>({...entry,x:(i-(items.length-1)/2)*spacing,
  height:1.963*entry.count/Math.max(1,peak)}));
}

