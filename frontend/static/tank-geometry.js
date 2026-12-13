/* Minimal simple-ring validation. The server performs final topology validation. */
(function(root) {
  'use strict';
  function closeRing(corners) {
    if (!Array.isArray(corners) || corners.length < 3) throw new Error('Record at least three distinct boundary points.');
    if (corners.some(c => !Array.isArray(c) || c.length !== 2 || c.some(v => !Number.isFinite(v)) || Math.abs(c[0]) > 180 || Math.abs(c[1]) > 90)) throw new Error('Invalid corner coordinate.');
    if (new Set(corners.map(c => c.join(','))).size !== corners.length) throw new Error('Corners must be distinct. The close button adds the first corner automatically.');
    // Shift to the first corner to avoid cancellation with large lon/lat values.
    const local = corners.map(c => [c[0]-corners[0][0], c[1]-corners[0][1]]);
    const cross = (a,b,c) => (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
    const on = (a,b,p) => cross(a,b,p) === 0 && p[0]>=Math.min(a[0],b[0]) && p[0]<=Math.max(a[0],b[0]) && p[1]>=Math.min(a[1],b[1]) && p[1]<=Math.max(a[1],b[1]);
    const intersects = (a,b,c,d) => {
      const x=cross(a,b,c), y=cross(a,b,d), z=cross(c,d,a), w=cross(c,d,b);
      return (Math.sign(x)*Math.sign(y)<0 && Math.sign(z)*Math.sign(w)<0) || on(a,b,c) || on(a,b,d) || on(c,d,a) || on(c,d,b);
    };
    let area=0;
    for(let i=0;i<local.length;i++) {
      const a=local[i],b=local[(i+1)%local.length]; area+=a[0]*b[1]-b[0]*a[1];
      for(let j=i+1;j<local.length;j++) {
        if(j===i+1 || (i===0 && j===local.length-1)) continue;
        if(intersects(a,b,local[j],local[(j+1)%local.length])) throw new Error('Boundary crosses or touches itself. Clear or undo and record boundary points in order.');
      }
    }
    if(Math.abs(area)<1e-16) throw new Error('Corners must enclose an area, not a straight line.');
    return [...corners.map(c=>[...c]), [...corners[0]]];
  }
  // Conservative spacing in metres. Device accuracy is an estimate, not a guarantee.
  function validFix(f) {
    if (!f || ![f.lon,f.lat,f.accuracy].every(Number.isFinite) ||
        Math.abs(f.lon)>180 || Math.abs(f.lat)>90 || f.accuracy<0)
      throw new Error('Invalid GPS coordinate or accuracy.');
  }
  function distance(a,b) {
    const rad = Math.PI/180;
    const x = Math.sin((b.lat-a.lat)*rad/2)**2 + Math.cos(a.lat*rad)*Math.cos(b.lat*rad)*Math.sin((b.lon-a.lon)*rad/2)**2;
    return 6371000*2*Math.atan2(Math.sqrt(Math.min(1,x)),Math.sqrt(Math.max(0,1-x)));
  }
  function nearby(a,b) { return distance(a,b) <= Math.max(3,a.accuracy+b.accuracy); }
  function acceptGpsFix(fixes,fix) {
    validFix(fix); fixes.forEach(validFix);
    const index=fixes.findIndex(f=>nearby(f,fix));
    return {accepted:index<0, nearIndex:index};
  }
  function polygonFromGps(fixes) {
    if (!Array.isArray(fixes) || fixes.length<3) throw new Error('Record at least three well-separated GPS points.');
    fixes.forEach(validFix);
    for(let i=0;i<fixes.length;i++) for(let j=i+1;j<fixes.length;j++)
      if(nearby(fixes[i],fixes[j])) throw new Error('GPS points are too close for their accuracy estimates. Undo or clear and record well-separated boundary points.');
    return {geometry:{type:'Polygon',coordinates:[closeRing(fixes.map(f=>[f.lon,f.lat]))]},
      accuracy_m:fixes.reduce((m,f)=>Math.max(m,f.accuracy),0)};
  }
  function median(values) {
    const s=[...values].sort((a,b)=>a-b), m=s.length>>1;
    return s.length%2 ? s[m] : (s[m-1]+s[m])/2;
  }
  // Repeated readings: every fix is used, none is dropped for poor accuracy.
  // Stored summary = median position, spread (largest distance from that median), count.
  // Accuracy = the larger of the median device accuracy and twice the spread.
  const MIN_READINGS=10;
  function summarizeReadings(readings,minReadings) {
    if (!Array.isArray(readings) || !readings.length) throw new Error('No GPS readings were captured.');
    readings.forEach(validFix);
    const lon=median(readings.map(r=>r.lon)), lat=median(readings.map(r=>r.lat));
    const centre={lat,lon};
    const spread=readings.reduce((m,r)=>Math.max(m,distance(centre,r)),0);
    const device=median(readings.map(r=>r.accuracy));
    const n=readings.length;
    return {lon,lat,n,spread_m:spread,device_accuracy:device,
      accuracy:Math.max(device,2*spread),
      low_count:n<(minReadings||MIN_READINGS),
      timestamp:Math.max(...readings.map(r=>r.timestamp))};
  }
  const api={closeRing,acceptGpsFix,polygonFromGps,distance,summarizeReadings,median,MIN_READINGS}; root.TankGeometry=api;
  if(typeof module==='object' && module.exports) module.exports=api;
})(typeof globalThis!=='undefined'?globalThis:this);
