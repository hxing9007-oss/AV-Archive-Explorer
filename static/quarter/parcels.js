// Start the single read alongside the Three.js module graph. No persistent snapshot.
export const parcels=fetch('/api/studio/chrono-city/streets',{cache:'no-store'})
 .then(r=>{if(!r.ok)throw Error('HTTP '+r.status);return r.json()})
 .catch(error=>({error}));
