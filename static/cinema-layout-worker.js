importScripts('/static/cinema-layout.js?v=8.59.14');
self.onmessage=event=>{
 const {rows,edges,options}=event.data;
 const solved=self.CinemaUniverseLayout.solve(rows,edges,options);
 self.postMessage({solved,check:self.CinemaUniverseLayout.verify(solved.nodes,edges)});
};
