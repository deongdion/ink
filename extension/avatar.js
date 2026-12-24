/* BloubAgent/avatar 51343b7, src/component/element.ts as <agent-avatar>. Built, not written by hand: see README.md. */
(function(){let e=Math.PI*2,t=(e,t,n)=>Math.min(n,Math.max(t,e)),n=(e,t,n)=>e+(t-e)*n,r=(e,n,r)=>{let i=t((r-e)/(n-e),0,1);return i*i*(3-2*i)},i=e=>e*Math.PI/180,a=(e,t,n=t*.75)=>{let r=Math.abs(e);return r<=n?e:Math.sign(e)*(n+(t-n)*Math.tanh((r-n)/(t-n)))};var o=class extends Error{value;constructor(e){super(`Expected a #rrggbb colour, got "${e}"`),this.name=`InvalidColorError`,this.value=e}};let s=e=>/^#[0-9a-f]{6}$/i.test(e);function c(e){if(!s(e))throw new o(e);let t=Number.parseInt(e.slice(1),16);return[(t>>16&255)/255,(t>>8&255)/255,(t&255)/255]}let l=(e,t,r)=>[n(e[0],t[0],r),n(e[1],t[1],r),n(e[2],t[2],r)];function u(e,{brightness:n,saturation:r}){let i=(e[0]+e[1]+e[2])/3,a=e=>t((i+(e-i)*r)*n,0,1);return[a(e[0]),a(e[1]),a(e[2])]}function d(e){let t=Math.max(...e,2**-52);return[e[0]/t,e[1]/t,e[2]/t]}let f=/* @__PURE__ */ function(e){return e.Idle=`idle`,e.Listening=`listening`,e.Thinking=`thinking`,e.Working=`working`,e.Speaking=`speaking`,e.Sleeping=`sleeping`,e}({}),p=/* @__PURE__ */ function(e){return e.Auto=`auto`,e.Neutral=`neutral`,e.Smile=`smile`,e.Wink=`wink`,e.Thoughtful=`thoughtful`,e.Focused=`focused`,e.Curious=`curious`,e.Doubtful=`doubtful`,e.Surprised=`surprised`,e.Proud=`proud`,e.Sorry=`sorry`,e.Flustered=`flustered`,e.Fierce=`fierce`,e.Drowsy=`drowsy`,e.Asleep=`asleep`,e}({}),m=/* @__PURE__ */ function(e){return e.Matte=`matte`,e.White=`white`,e.Satin=`satin`,e.Glossy=`glossy`,e}({}),h=/* @__PURE__ */ function(e){return e.Flat=`flat`,e.Solid=`solid`,e}({}),g=/* @__PURE__ */ function(e){return e.Default=`default`,e.Red=`red`,e}({}),_=/* @__PURE__ */ function(e){return e[e.None=0]=`None`,e[e.Question=1]=`Question`,e[e.Exclamation=2]=`Exclamation`,e[e.Check=3]=`Check`,e[e.Globe=4]=`Globe`,e}({}),v=/* @__PURE__ */ function(e){return e[e.Oval=0]=`Oval`,e[e.Arc=1]=`Arc`,e[e.Chevron=2]=`Chevron`,e}({}),y=/* @__PURE__ */ function(e){return e[e.Solid=0]=`Solid`,e[e.Satin=1]=`Satin`,e[e.Glossy=2]=`Glossy`,e}({}),b={mood:`idle`,expression:`auto`,palette:`default`,eyeFinish:`matte`,coreForm:`solid`},x={shape:0,size:1,lid:1,slope:0,cheek:0,bend:1},S={...x,shape:1},C=e=>[e,e],w=(e,t={})=>({eyes:e,tilt:0,look:[0,0],gesture:`none`,blinks:!0,lasts:1/0,...t}),T={neutral:w(C(x)),smile:w(C(S),{lasts:2.6}),wink:w([x,S],{tilt:4,lasts:1.4}),thoughtful:w(C(x),{tilt:3,look:[.04,.1]}),focused:w(C({...x,lid:.5,slope:-.16}),{look:[0,-.03]}),curious:w([{...x,size:.92},{...x,size:1.08}],{tilt:8,look:[0,.03]}),doubtful:w([x,{...x,lid:.1}],{tilt:-6,look:[-.05,0]}),surprised:w(C({...x,size:1.12}),{look:[0,.03],gesture:`hop`,lasts:1.6}),proud:w(C({...x,cheek:.62}),{tilt:-4,look:[0,.03],gesture:`hop`,lasts:2.8}),sorry:w(C({...x,lid:.45,slope:.5}),{tilt:5,look:[0,-.07],lasts:3.6}),flustered:w(C({...x,shape:2}),{gesture:`shake`,lasts:2.4}),fierce:w(C({...x,lid:.42,slope:-.5}),{look:[0,-.02]}),drowsy:w(C({...x,lid:0}),{tilt:4,look:[0,-.04]}),asleep:w(C({...S,bend:-1}),{blinks:!1})},E={view:1.3,outline:{twoLobes:.016,threeLobes:.01,speed:[1.1,1.5]},light:[.45,.9],inside:{opacity:.84,whiteness:.38,falloff:.34},membrane:{start:.04,opacity:.97,saturation:1.12,brightness:.95,litWhiteness:.2},shine:{direction:[.6,.8],opacity:.62,glow:.16,glowCenter:[.36,.46],glowTightness:7},ring:{inner:.62,base:.12,beam:.6},core:{radius:.72,softness:.045,opacity:.96,parallax:.1,rounding:.2,gap:.012,shadeWidth:.24,shade:.6,shadeSaturation:1.5,shadeBrightness:.93},solid:{picture:{size:160,view:1.28},axis:.4,haze:.051,opacity:.9,veil:{whiteness:.3,center:.09,rim:.29},mist:{color:[.925,.93,.955],front:.1,back:.6},edge:{seeds:[.7,3.9,5.6],waver:[.035,.025],part:.018,gape:.125,lag:.84},neck:{life:.985,thickness:.34,lean:.12,flare:2.2,softness:.14},drop:{roundness:.7,apart:.045,wander:.045,slide:.06,stray:.04},join:{shoulder:.13,rounding:.42},light:{key:[-.55,.75,.62],wrap:.3,shadow:.2,dark:[.7,.71,.78],half:[.89,.9,.94],hollow:[.7,.71,.83],fillFrom:[.8,-.2,.5],fill:[.08,.09,.128],rim:[.072,.078,.1],glint:.14}},globe:{radius:.7,line:.04,tilt:.3,meridians:2,parallels:.5,speed:1.3},symbol:{size:.62,center:[-.26,0],line:.2,softness:[.025,.12],backdrop:.8,fadeTowards:[.8,.6],sway:[.3,1.1]},eye:{width:.086,height:.158,gap:.19,line:.04,arcRadius:.104,arcAngle:1.12,rounding:.025,limit:.8,lidGrowth:.2,cheekGrowth:.14,glowReach:.04},satin:{sheen:.62,amount:.5},glossy:{spot:[-.012,.075],radius:.042,opacity:.75}},D=(e,t)=>e[Math.floor(t)%e.length]??e[0],O=({spots:e,beat:t,unevenness:n,face:r,gaze:i,center:a})=>o=>{let s=D(e,o/t+n*(1+Math.sin(o)));return{face:[a[0]+s[0]*r,a[1]+s[1]*r],gaze:[s[0]*i,s[1]*i]}},k=({line:e,sweep:t,face:n,gaze:r})=>i=>{let a=i/e%1,o=2*(a<t?a/t:(1-a)/(1-t))-1;return{face:[n[0]*o,n[1]],gaze:[r[0]*o,r[1]]}},A=e=>()=>({face:e,gaze:[0,0]}),j=O({spots:[[0,0],[.16,.06],[-.14,-.02],[.05,-.1],[-.18,.08]],beat:2.7,unevenness:.25,face:1,gaze:.3,center:[0,.06]}),M=k({line:1.4,sweep:.82,face:[.12,-.2],gaze:[.06,-.05]}),N={expression:`neutral`,symbol:0,tempo:.14,tilt:0,bob:{height:0,rate:.5},ring:0,coreOpacity:1,busy:!1,faceAside:!1,nudge:!1,gesture:`none`,attend:j},P={defaults:b,moods:{idle:N,listening:{...N,tempo:.2,tilt:-5,bob:{height:.02,rate:.55},ring:.5},thinking:{...N,expression:`thoughtful`,tempo:.32,tilt:10,bob:{height:.085,rate:1},ring:1,coreOpacity:.6,gesture:`hop`},working:{...N,expression:`focused`,tempo:.45,bob:{height:.035,rate:1.25},ring:1,coreOpacity:.85,busy:!0,attend:M},speaking:{...N,tempo:.2,tilt:3,bob:{height:.018,rate:.7},ring:.35},sleeping:{...N,expression:`asleep`,tempo:.06,coreOpacity:.65,busy:!0,attend:A([0,-.02])}},expressions:T,palettes:{default:{membrane:`#dfe3ee`,core:`#ffffff`,symbol:[`#5a78ff`,`#35b8ff`]},red:{membrane:`#a3172b`,core:`#ff5c68`,eye:`#22060a`,line:`#ffb3b8`,symbol:[`#ffffff`,`#ff9aa2`],alert:[`#ffffff`,`#ff9aa2`],restingExpression:`fierce`}},tones:{ink:{brightness:.5,saturation:2.2,coreShare:.4},symbolFade:.4,alert:[`#f5304a`,`#ff6f61`],eyeHue:{brightness:.5,saturation:2.6,coreShare:.5},darkEye:{base:`#0b0a0e`,hueBrightness:.13,hueAmount:.6},lightEye:{base:`#ffffff`,hueBrightness:1,hueAmount:.08}},motion:{maxStep:.05,springs:{tilt:{period:.65,bounce:.2},hop:{period:.5,bounce:.1},shake:{period:.24,bounce:.82},bob:{period:.6,bounce:0},ring:{period:.6,bounce:0},coreOpacity:{period:.6,bounce:0},stage:{period:.35,bounce:0},cleavage:{period:1.25,bounce:.1},level:{period:.16,bounce:0},presence:{period:.45,bounce:0},sleep:{period:.9,bounce:0},gaze:{period:.24,bounce:0},face:{period:.5,bounce:0},lean:{period:1.1,bounce:.1},look:{period:.5,bounce:0},color:{period:1,bounce:0},lids:{period:.35,bounce:0},coreForm:{period:.7,bounce:0},jelly:{period:.42,bounce:.8},ripple:{period:.3,bounce:.86}},swaps:{eyes:{hide:.09,show:.14},symbol:{hide:.18,show:.28,hiddenScale:.45}},blink:{close:.08,hold:.03,open:.17,gap:[2.2,5.4],doubleChance:.15,doubleGap:.16,shut:.07},follow:{reach:.9,face:[.42,.4],restHeight:.04,asideCenter:[.49,0],asideRange:[.08,.1],gaze:.08},lean:[.2,.14],gestures:{hop:1.5,shake:1.9,nudge:1.3,nudgeDelay:.3,nudgeEvery:2.4},press:{depth:.16,push:4,release:1.9,speed:9,most:.3,spread:.75,sink:.4,wince:.55,ripple:{touch:9,release:22,speed:42,most:1.6,strength:3.6}},pull:{reach:.19,follow:.03,spread:{min:.28,max:.62,drag:.75},rim:.8,face:.22,holding:{period:.28,bounce:.25},release:{period:.62,bounce:.6},speed:3,most:.26},turns:{flip:{duration:1.05,takeoff:.2,landing:.74,windUp:.22,leap:.16,crouch:.1,stretch:.05,followThrough:.16},spin:{duration:1.05,takeoff:.2,landing:.76,windUp:.4,leap:.07,crouch:.05,stretch:.03,followThrough:.25},depth:.84},voice:{bodySwell:{listening:.04,speaking:.06},coreSwell:{listening:.24,speaking:.1},lift:.05,eyeGrowth:.08},sleep:{breath:.03,breathPeriod:4.2,sink:.09},bobSquash:.8,ring:{speed:1,boost:2.2},division:{first:[.16,.88],second:[.4,.72],turnSpeed:.22,startAngle:.4},tearing:{tick:1/120,rate:30,cycle:8.2,open:[.5,1.85,3.2],close:[6.65,5.9,5.15],restTempo:.14,eagerness:.5,opening:{period:1.25,bounce:0},neck:{period:1.35,bounce:0},breaks:.94,hold:{period:.8,bounce:0},recoil:{period:.34,bounce:.74},smoothing:{period:.95,bounce:0},rounding:{period:2,bounce:.15},drawn:{amount:.15,spring:{period:.91,bounce:0}},rebound:{period:.345,bounce:.86},reach:{amount:.07,spring:{period:.455,bounce:0}},join:{meet:.13,duration:.62,rush:.62,touch:.12},settle:{period:.435,bounce:.875},ripple:{period:.185,bounce:.87},blows:{torn:{whole:-1.5,ripple:-1.3},met:{whole:-2.5,ripple:1},joined:{whole:.55,ripple:-.7}},drifting:{apart:[3.7,4.9,3.1],along:[5.3,4.1,6.1]},turning:{speed:.42,wander:.55,wanderRate:.63}}},look:E};var ee=class{#e;#t;#n;#r;#i;constructor(e,t){this.#r=e,this.#i=this.#n=e.close+e.hold+e.open,this.#e=t,this.#t=this.#o()}#a(){return this.#e=this.#e*48271%0x7fffffff,this.#e/0x7fffffff}#o(){let{doubleChance:e,doubleGap:t,gap:r}=this.#r;return this.#a()<e?t:n(r[0],r[1],this.#a())}step(e){if(this.#n>=this.#i){if(this.#t-=e,this.#t>0)return 0;this.#t=this.#o(),this.#n=0}this.#n+=e;let t=this.#n,{close:n,hold:i}=this.#r;return t<n?r(0,n,t):1-r(n+i,this.#i,t)}},F=class{value;velocity=0;target;#e=0;#t=0;constructor(e,t){this.value=e,this.target=e,this.tune(t)}tune({period:t,bounce:n}){this.#e=e/t,this.#t=1-n}reset(e){this.value=e,this.target=e,this.velocity=0}step(e){let t=this.#e,n=this.#t,r=this.value-this.target;if(n>=1){let n=this.velocity+t*r,i=Math.exp(-t*e),a=r+n*e;return this.value=this.target+a*i,this.velocity=(n-t*a)*i,this.value}let i=t*Math.sqrt(1-n*n),a=(this.velocity+n*t*r)/i,o=Math.exp(-n*t*e),s=Math.cos(i*e),c=Math.sin(i*e);return this.value=this.target+o*(r*s+a*c),this.velocity=o*((a*i-n*t*r)*s-(r*i+n*t*a)*c),this.value}kick(e){this.velocity=Math.max(this.velocity,e)}knock(e,t){return this.velocity=t*Math.tanh((this.velocity+e)/t),this.velocity}},I=class{#e;constructor(e,t){this.#e=e.map(e=>new F(e,t))}aim(e){this.#e.forEach((t,n)=>{t.target=e[n]??t.target})}step(e){for(let t of this.#e)t.step(e)}at(e){let t=this.#e[e];if(!t)throw RangeError(`No spring at ${e}`);return t.value}},L=class{#e;#t=0;#n;constructor(e,t){this.#e=e,this.#n=t}get shown(){return this.#e}get cover(){return this.#t}step(e,n){let r=n!==this.#e;this.#t=t(this.#t+(r?e/this.#n.hide:-e/this.#n.show),0,1),r&&this.#t>=1&&(this.#e=n)}};let te=(e,t)=>t*Math.tanh(Math.max(e,0)/t),ne=(e,t)=>{let n=Math.max(e,0)/t;return 1-Math.exp(-n*n)},re=(e,r)=>n(r.min,r.max,t(e,0,1));function ie(e,t,n){let i=Math.hypot(e[0],e[1]),a=Math.atan2(t[1],t[0]),o=Math.atan2(e[1],e[0])-a,s=a+Math.atan2(Math.sin(o),Math.cos(o))*r(.25,.55,i);return[Math.cos(s)*n,Math.sin(s)*n]}var ae=class{#e;#t;#n;#r;#i=null;#a=[0,0];#o=!1;constructor(e){this.#e=e,this.#t=new F(0,e.holding),this.#n=new F(0,e.holding),this.#r=new F(0,e.holding)}get held(){return this.#o}get anchor(){return this.#a}get vector(){return[this.#t.value,this.#n.value]}get strength(){return t(this.#r.value,0,1)}get spread(){return re(this.#r.value,this.#e.spread)}get rate(){return Math.hypot(this.#t.velocity,this.#n.velocity)}get resting(){return!this.#o&&this.#t.value===0&&this.#n.value===0&&this.#t.velocity===0&&this.#n.velocity===0&&this.#r.value===0&&this.#r.velocity===0}grab(e){this.#i=e,this.#o=!0;let t=Math.hypot(e[0],e[1]),n=t>this.#e.rim?this.#e.rim/t:1;this.#a=[e[0]*n,e[1]*n],this.#t.tune(this.#e.holding),this.#n.tune(this.#e.holding),this.#r.tune(this.#e.holding),this.#t.target=0,this.#n.target=0}dragTo(e){let t=this.#i;if(!this.#o||!t)return;let n=e[0]-t[0],r=e[1]-t[1],i=Math.hypot(n,r);if(this.#r.target=ne(i,this.#e.spread.drag),i<1e-9){this.#t.target=0,this.#n.target=0;return}let a=[n/i,r/i];this.#a=ie(t,a,this.#e.rim);let o=te(i,this.#e.reach);this.#t.target=a[0]*o,this.#n.target=a[1]*o}letGo(){if(this.#o){this.#o=!1,this.#i=null;for(let e of[this.#t,this.#n])e.tune(this.#e.release),e.target=0;this.#r.tune(this.#e.release),this.#r.target=0,this.#s()}}step(e){if(this.resting)return;this.#t.step(e),this.#n.step(e),this.#r.step(e),this.#s();let t=Math.abs(this.#t.value)<1e-4&&Math.abs(this.#n.value)<1e-4&&Math.abs(this.#t.velocity)<.001&&Math.abs(this.#n.velocity)<.001&&Math.abs(this.#r.value)<1e-4&&Math.abs(this.#r.velocity)<.001;!this.#o&&t&&(this.#t.reset(0),this.#n.reset(0),this.#r.reset(0))}reset(){this.#o=!1,this.#i=null,this.#t.reset(0),this.#n.reset(0),this.#r.reset(0)}#s(){let{speed:e}=this.#e,n=Math.hypot(this.#t.velocity,this.#n.velocity);if(n<=e)return;let r=e/n;this.#t.velocity=t(this.#t.velocity*r,-e,e),this.#n.velocity=t(this.#n.velocity*r,-e,e)}};let R=.02;var z=class{split=0;merge=0;#e;#t;#n;#r;#i;#a;#o;#s;#c=null;#l=!1;#u=1;constructor(e){this.#e=e,this.#t=new F(0,e.opening),this.#n=new F(0,e.neck),this.#r=new F(0,e.hold),this.#i=new F(1,e.smoothing),this.#a=new F(0,e.rounding),this.#o=new F(0,e.rebound),this.#s=new F(0,e.ripple)}get pull(){return this.#n.value}get tension(){return this.#r.value}get rough(){return this.#i.value}get round(){return this.#a.value*this.#u}get stretch(){return this.#o.value}get ripple(){return this.#s.value}step(e,t){let n=this.#c===null||this.split===0;!t&&this.#t.target===1&&(this.#c=0),t&&n&&this.#t.target===0&&(this.#c=null,this.#t.reset(0),this.#t.target=1),t||(this.#t.target=0),this.#t.step(e),this.#s.step(e),this.#c===null?this.#d(e):this.#f(e,this.#c)}#d(e){let{hold:n,recoil:r,rebound:i,drawn:a,blows:o,breaks:s}=this.#e,c=this.split;this.split=t(this.#t.value,0,1),this.merge=0,this.#u=1,this.#n.target=this.split,this.#n.step(e);let l=(this.split>c+1e-5||this.pull<this.split-R)&&this.pull<s;this.#l&&!l&&this.#p(o.torn),this.#l=l,this.#r.tune(l?n:r),this.#r.target=l?this.split:0,this.#r.step(e),this.split<R&&this.pull<.05?(this.#i.reset(1),this.#a.reset(0)):l||(this.#i.target=0,this.#i.step(e),this.#a.target=1,this.#a.step(e)),this.#o.tune(l?a.spring:i),this.#o.target=l?a.amount*this.split*this.split:0,this.#o.step(e)}#f(e,n){let{join:r,reach:i,settle:a,blows:o}=this.#e,s=e=>(e-r.meet)/r.duration,[c,l]=[s(n),s(n+e)];c<0&&l>=0&&this.#p(o.met),c<1&&l>=1&&this.#p(o.joined);let u=t(l,0,1),d=u===1,f=l<0;this.split=d?0:1-(r.rush*Math.sqrt(u)+(1-r.rush)*u*u),this.#u=1-u,this.merge=t(l/r.touch,0,1)*(1-u**5),this.#o.tune(f?i.spring:a),this.#o.target=f?i.amount:0,this.#o.step(e),this.#n.reset(+!d),this.#r.reset(0),this.#i.reset(+!!d),this.#l=!1,this.#c=n+e}#p({whole:e,ripple:t}){this.#o.velocity+=e,this.#s.velocity+=t}},oe=class{#e;#t;#n=0;#r=0;#i=0;#a=0;#o=0;#s;constructor(e){this.#e=e,this.#t=[new z(e),new z(e),new z(e)],this.#s=this.#c()}get frame(){return this.#s}step(e,t){let{tick:n,rate:r,cycle:i,open:a,close:o,turning:s}=this.#e;for(this.#a+=e;this.#a>=n;this.#a-=n){this.#n=(this.#n+n*t)%i,this.#r+=n*s.speed,this.#i+=n,this.#o+=n;for(let e of[0,1,2])this.#t[e].step(n,this.#n>a[e]&&this.#n<o[e])}this.#o<1/r-n/2||(this.#o=0,this.#s=this.#c())}#c(){let[e,t,n]=this.#t,r=r=>[r(e),r(t),r(n)];return{split:r(e=>e.split),pull:r(e=>e.pull),tension:r(e=>e.tension),rough:r(e=>e.rough),merge:r(e=>e.merge),round:r(e=>e.round),stretch:r(e=>e.stretch),ripple:r(e=>e.ripple),drift:this.#l(this.#e.drifting.apart),slide:this.#l(this.#e.drifting.along),spin:this.#u()}}#l([t,n,r]){let i=(t,n)=>Math.sin(e*this.#i/t+n);return[i(t,0),i(n,e/3),i(r,2*e/3)]}#u(){let{wander:t,wanderRate:n}=this.#e.turning,r=this.#r%e,i=t*Math.sin(this.#r*n),[a,o,s,c]=[Math.cos(r),Math.sin(r),Math.cos(i),Math.sin(i)];return[a,0,-o,o*c,s,a*c,o*s,-c,a*s]}},B=class{angle=0;height=0;squash=0;#e=null;#t;constructor(e){this.#t=e}start(){this.#e??=0}step(i){if(this.#e===null)return;let{duration:a,takeoff:o,landing:s,windUp:c,leap:l,crouch:u,stretch:d,followThrough:f}=this.#t;this.#e+=i;let p=this.#e/a;if(p>=1)this.#e=null,this.angle=this.height=this.squash=0;else if(p<o){let e=r(0,o,p);this.angle=-c*e,this.squash=u*e}else if(p<s){let t=(p-o)/(s-o);this.angle=n(-c,e,t-.6*Math.sin(e*t)/e),this.height=l*4*t*(1-t),this.squash=n(u,0,r(0,.25,t))-d*Math.sin(Math.PI*t)}else{let n=t((p-s)/(1-s),0,1),r=1.6*Math.sin(Math.PI*n)*(1-n);this.angle=e+f*r,this.height=0,this.squash=u*1.25*r}}};let se=e=>r(-.1,.6,Math.sin(e*1.5)+.4*Math.sin(e*.8+1))*(.55+.45*Math.sin(e*10)*Math.sin(e*5.7)),ce=e=>r(-.5,.2,Math.sin(e*1.2))*(.35+.65*Math.abs(Math.sin(e*7+Math.sin(e*2)))),le={matte:0,white:0,satin:1,glossy:2},ue=({base:e,hueBrightness:t,hueAmount:n},r)=>l(c(e),[r[0]*t,r[1]*t,r[2]*t],n),V=(e,[t,n])=>Number(e>t&&e<n),H=e=>[e.size,e.lid,e.slope,e.cheek];var de=class{#e;#t;#n=1/0;#r;#i=null;#a=null;#o=!1;#s=!1;#c=0;#l;#u;#d=0;#f=0;#p;#m=0;#h=0;#g=0;#_;#v;#y;#b;#x;#S;#C;#w;#T;#E;#D;#O;#k;#A;#j;#M;#N;#P;#F;#I;#L;#R;#z;#B;#V;#H;#U;#W;#G;constructor(e=P,t=1){let{springs:n,swaps:r,blink:i,division:a,turns:o}=e.motion,{mood:s,expression:c,palette:l,eyeFinish:u,coreForm:d}=e.defaults,f=e.moods[s];this.#_=e,this.#e=s,this.#t=c,this.#r=u,this.#l=e.palettes[l],this.#u=this.expression;let{eyes:p}=e.expressions[this.#u];this.#p=a.startAngle,this.#v=new ee(i,t),this.#y=new F(f.tilt,n.tilt),this.#b=new F(0,n.hop),this.#x=new F(0,n.shake),this.#S=new F(0,n.jelly),this.#C=new F(0,n.ripple),this.#w=new ae(e.motion.pull),this.#T=new B(o.flip),this.#E=new B(o.spin),this.#D=new F(f.ring,n.ring),this.#O=new F(f.coreOpacity,n.coreOpacity),this.#k=new F(0,n.stage),this.#A=new F(Number(d===`solid`),n.coreForm),this.#j=new oe(e.motion.tearing),this.#M=new F(0,n.level),this.#N=new F(0,n.presence),this.#P=new F(0,n.presence),this.#F=new F(0,n.sleep),this.#I=new I([f.bob.height,f.bob.rate],n.bob),this.#L=new I([0,0],n.cleavage),this.#R=new I([0,0],n.gaze),this.#z=new I(f.attend(0).face,n.face),this.#B=new I([0,0],n.lean),this.#V=new I([0,0],n.look),this.#H=new I(this.#q(),n.color),this.#U=[new I(H(p[0]),n.lids),new I(H(p[1]),n.lids)],this.#W=new L(this.#u,r.eyes),this.#G=new L(f.symbol,r.symbol)}get mood(){return this.#e}get expression(){let e=this.#K.expression,t=this.#c<this.#n?this.#t:`auto`,n=t===`auto`||this.#e===`sleeping`?e:t,r=this.#l.restingExpression??`neutral`;return n===`auto`||n===`neutral`&&t===`auto`?r:n}get#K(){return this.#_.moods[this.#e]}setMood(e){e!==this.#e&&(this.#e=e,this.#d=this.#c+this.#_.motion.gestures.nudgeDelay,this.#H.aim(this.#q()),this.play(this.#K.gesture))}play(e){if(this.#o)return;let{gestures:t}=this.#_.motion;switch(e){case`none`:return;case`hop`:return this.#b.kick(t.hop);case`shake`:return this.#x.kick(t.shake);case`flip`:return this.#T.start();case`spin`:return this.#E.start()}}setPressed(e){if(e===this.#s)return;this.#s=e;let{depth:t,push:n,release:r,speed:i,ripple:a}=this.#_.motion.press;this.#S.target=e&&!this.#o?-t:0,this.#o||(this.#S.knock(e?-n:r,i),this.#C.knock(e?a.touch:a.release,a.speed))}grab(e){this.#o||this.#w.grab(e)}dragTo(e){this.#o||this.#w.dragTo(e)}releasePull(){this.#w.letGo()}setExpression(e){e!==this.#t&&(this.#t=e,this.#n=e===`auto`?1/0:this.#c+this.#_.expressions[e].lasts)}setEyeFinish(e){this.#r=e,this.#H.aim(this.#q())}setCoreForm(e){this.#A.target=Number(e===`solid`)}setPalette(e){this.#l=typeof e==`string`?this.#_.palettes[e]:e,this.#H.aim(this.#q())}lookAt(e){this.#i=e}setVoiceLevel(e){this.#a=e===null?null:t(e,0,1)}setReducedMotion(e){this.#o=e,e&&(this.#S.reset(0),this.#C.reset(0),this.#w.reset())}#q(){let{tones:e}=this.#_,t=c(this.#l.membrane),n=c(this.#l.core),r=e=>u(l(t,n,e.coreShare),e),i=this.#K.symbol===2?this.#l.alert??e.alert:this.#l.symbol,a=i?i.flatMap(c):[...r(e.ink),...l(r(e.ink),t,e.symbolFade)],o=d(r(e.eyeHue)),s=this.#l.line?c(this.#l.line):r(e.ink),f=this.#r===`white`,p=this.#l.eye&&!f?c(this.#l.eye):ue(f?e.lightEye:e.darkEye,o);return[...t,...n,...a,...p,...s,f?0:this.#l.eyeGlow??0]}step(e){let n=t(e,0,this.#_.motion.maxStep),r=this.#K;this.#c+=n,this.#J(n,r),this.#X(n,r),this.#Q(n,r),this.#w.step(n),this.#$(n,r),this.#H.step(n)}#J(e,t){let n=this.expression,r=this.#_.expressions[n];n!==this.#u&&(this.#u=n,this.play(r.gesture)),this.#W.step(e,this.#Y(n)?n:this.#W.shown),this.#g=this.#_.expressions[this.#W.shown].blinks?this.#v.step(e):0,r.eyes.forEach((t,n)=>{let r=this.#U[n];r.aim(H(t)),r.step(e)}),this.#V.aim(r.look),this.#V.step(e),this.#y.target=t.tilt+r.tilt,this.#y.step(e)}#Y(e){let t=this.#_.expressions[this.#W.shown].eyes;return this.#_.expressions[e].eyes.some((e,n)=>e.shape!==t[n].shape||e.bend!==t[n].bend)}#X(e,t){let{face:n,gaze:r}=!t.busy&&this.#i!==null&&this.#i?this.#Z(this.#i,t):t.attend(this.#c);this.#z.aim(n),this.#R.aim(r);let{lean:i}=this.#_.motion,a=+!this.#w.held;this.#B.aim([n[0]*i[0]*a,n[1]*i[1]*a]);for(let t of[this.#z,this.#R,this.#B])t.step(e)}#Z([e,t],n){let{reach:r,face:i,restHeight:a,asideRange:o,asideCenter:s,gaze:c}=this.#_.motion.follow,l=Math.hypot(e,t),u=Math.tanh(l*r)/Math.max(l,2**-52),[d,f]=[e*u,t*u],[p,m]=n.faceAside?[o,s]:[i,[0,a]];return{face:[m[0]+d*p[0],m[1]+f*p[1]],gaze:[d*c,f*c]}}#Q(t,n){let{gestures:r,ring:i}=this.#_.motion,a=this.#e===`listening`,o=this.#e===`speaking`;this.#P.target=Number(a),this.#N.target=Number(o),this.#F.target=Number(this.#e===`sleeping`),this.#M.target=a||o?this.#a??(o?ce:se)(this.#c):0,n.nudge&&this.#c>this.#d&&!this.#o&&(this.#b.kick(r.nudge),this.#d=this.#c+r.nudgeEvery),this.#I.aim([this.#o?0:n.bob.height,n.bob.rate]),this.#m=(this.#m+t*this.#I.at(1)*e)%e,this.#D.target=n.ring,this.#h=(this.#h+t*(i.speed+i.boost*this.#D.value))%e,this.#I.step(t);for(let e of[this.#P,this.#N,this.#F,this.#M,this.#b,this.#x,this.#S,this.#C,this.#T,this.#E,this.#D])e.step(t)}#$(e,t){this.#G.step(e,t.symbol),this.#O.target=t.coreOpacity,this.#O.step(e);let{division:n,tearing:r}=this.#_.motion;this.#A.step(e),this.#k.target=Number(t.symbol!==0),this.#k.step(e),this.#o||(this.#f=(this.#f+e*t.tempo)%1,this.#p+=e*n.turnSpeed,this.#ee>0&&this.#j.step(e,(t.tempo/r.restTempo)**r.eagerness)),this.#L.aim([V(this.#f,n.first),V(this.#f,n.second)]),this.#L.step(e)}get#ee(){let{value:e,target:n}=this.#A;return Math.abs(e-n)<.004?n:t(e,0,1)}frame(){let{blink:r,voice:o,sleep:s,swaps:c,bobSquash:l,press:u,pull:d}=this.#_.motion,f=u.most*Math.tanh(this.#S.value/u.most),p=u.ripple.most*Math.tanh(this.#C.value/u.ripple.most),m=u.wince*t(-f/u.depth,0,1),h=n(1,r.shut,Math.max(this.#g,this.#W.cover,m)),g=t(this.#M.value,0,1),_=t(this.#N.value,0,1),v=t(this.#F.value,0,1),y=+!this.#o,b=Math.sin(this.#m)*this.#I.at(0),x=Math.cos(this.#m)*this.#I.at(0)*l,S=1+g*n(o.bodySwell.listening,o.bodySwell.speaking,_)+y*v*s.breath*Math.sin(this.#c*e/s.breathPeriod),C=this.#T.squash+this.#E.squash,{depth:w}=this.#_.motion.turns,T=e=>Math.hypot(Math.cos(e),w*Math.sin(e)),E=e=>[0,1,2].map(n=>t(this.#H.at(e*3+n),0,1)),D=e=>{let n=this.#_.expressions[this.#W.shown].eyes[e],r=this.#U[e];return{shape:n.shape,bend:n.bend,size:r.at(0)*(1+o.eyeGrowth*t(this.#P.value,0,1)),lid:r.at(1),slope:r.at(2),cheek:r.at(3),open:h}},O=this.#G.cover,[k,A]=this.#w.vector,j=Math.hypot(k,A),M=j>0?y*a(j,d.most)/j:0,N=[S*(1-x)*(1+C*.7)*(1-f*u.spread)*T(this.#E.angle),S*(1+x)*(1-C)*(1+f)*T(this.#T.angle)];return{time:this.#c,body:{offset:[this.#B.at(0)+this.#x.value,this.#B.at(1)+b+this.#b.value+this.#T.height+this.#E.height-C+f*u.sink+o.lift*_*g-s.sink*v],tilt:i(this.#y.value),turn:[this.#T.angle,this.#E.angle],stretch:N,stretchAngle:0,wobble:y*(1+p*u.ripple.strength),pull:{at:this.#w.anchor,vec:[k*M,A*M],spread:this.#w.spread,follow:d.follow,face:d.face}},colors:{membrane:E(0),core:E(1),symbol:E(2),symbolEnd:E(3),eye:E(4),line:E(5)},core:{symbol:this.#G.shown,opacity:this.#O.value*(1-O),scale:n(1,c.symbol.hiddenScale,O)*(1+n(o.coreSwell.listening,o.coreSwell.speaking,_)*g),cleavage:[t(this.#L.at(0),0,1),t(this.#L.at(1),0,1)],axis:this.#p,solidity:this.#ee,tearing:this.#j.frame,stage:t(this.#k.value,0,1)},ring:{strength:t(this.#D.value,0,1),phase:this.#h},face:{center:[this.#z.at(0)+this.#R.at(0)+this.#V.at(0),this.#z.at(1)+this.#R.at(1)+this.#V.at(1)],eyes:[D(0),D(1)],glow:t(this.#H.at(18),0,1),finish:le[this.#r]}}}},U=class extends Error{constructor(e){super(`The avatar shader failed to build: ${e}`),this.name=`ShaderError`}},W=class{#e;#t;#n;#r;#i=!1;#a=/* @__PURE__ */ new Map;constructor(e,t,n){this.#e=e,this.#r=e.getExtension(`KHR_parallel_shader_compile`)?.COMPLETION_STATUS_KHR,this.#t=e.createProgram(),this.#n=[[e.VERTEX_SHADER,t],[e.FRAGMENT_SHADER,n]].map(([t,n])=>{let r=e.createShader(t);if(!r)throw new U(`could not create a shader`);return e.shaderSource(r,n),e.compileShader(r),e.attachShader(this.#t,r),r}),e.linkProgram(this.#t)}get isReady(){if(this.#i)return!0;let e=this.#e;if(e.isContextLost()||this.#r!==void 0&&!e.getProgramParameter(this.#t,this.#r))return!1;if(!e.getProgramParameter(this.#t,e.LINK_STATUS)){if(e.isContextLost())return!1;throw new U([...this.#n.map(t=>e.getShaderInfoLog(t)),e.getProgramInfoLog(this.#t)].filter(Boolean).join(`
`))}for(let t of this.#n)e.deleteShader(t);return this.#i=!0,!0}use(){this.#e.useProgram(this.#t)}int(e,t){this.#e.uniform1i(this.#o(e),t)}float(e,t){this.#e.uniform1f(this.#o(e),t)}vec2(e,[t,n]){this.#e.uniform2f(this.#o(e),t,n)}vec3(e,[t,n,r]){this.#e.uniform3f(this.#o(e),t,n,r)}vec3s(e,t){this.#e.uniform3fv(this.#o(e),t)}vec4s(e,t){this.#e.uniform4fv(this.#o(e),t)}mat3(e,t){this.#e.uniformMatrix3fv(this.#o(e),!1,t)}dispose(){this.#e.deleteProgram(this.#t)}#o(e){let t=this.#a.get(e);return t===void 0&&(t=this.#e.getUniformLocation(this.#t,e),this.#a.set(e,t)),t}};let G=`
const float PI = 3.14159265;
float luminance(vec3 c) { return dot(c, vec3(0.299, 0.587, 0.114)); }
vec3 saturate3(vec3 c, float amount) { return mix(vec3((c.r + c.g + c.b) / 3.0), c, amount); }
float softMax(float a, float b, float k) { float h = max(k - abs(a - b), 0.0) / k; return max(a, b) + h * h * k * 0.25; }
float cover(float d, float soft) { return 1.0 - smoothstep(-soft, soft, d); }
vec2 turn(vec2 p, float a) { float c = cos(a), s = sin(a); return vec2(c * p.x - s * p.y, s * p.x + c * p.y); }
float segment(vec2 p, vec2 a, vec2 b, float r) { vec2 d = b - a; return length(p - a - d * clamp(dot(p - a, d) / dot(d, d), 0.0, 1.0)) - r; }
/** Distance to an arc centred on +y, half as wide as the given angle, with round ends. */
float arc(vec2 p, float radius, float halfAngle, float r) {
  p.x = abs(p.x);
  return (atan(p.x, p.y) <= halfAngle ? abs(length(p) - radius) : length(p - radius * vec2(sin(halfAngle), cos(halfAngle)))) - r;
}
/** Turns a point of the ball: x over the top, y sideways. */
vec3 turnBall(vec3 p, vec2 a) {
  vec2 c = cos(a), s = sin(a);
  p = vec3(p.x, p.y * c.x + p.z * s.x, p.z * c.x - p.y * s.x);
  return vec3(p.x * c.y + p.z * s.y, p.y, p.z * c.y - p.x * s.y);
}
/** The opposite of turnBall. */
vec3 unturnBall(vec3 p, vec2 a) {
  vec2 c = cos(a), s = sin(a);
  p = vec3(p.x * c.y - p.z * s.y, p.y, p.z * c.y + p.x * s.y);
  return vec3(p.x, p.y * c.x - p.z * s.x, p.z * c.x + p.y * s.x);
}
/** Premultiplied "over". */
void layer(inout vec4 under, vec3 color, float alpha) { alpha = clamp(alpha, 0.0, 1.0); under = vec4(color * alpha, alpha) + under * (1.0 - alpha); }
`,K=e=>e.replace(/([a-z])([A-Z])/g,`$1_$2`).toUpperCase(),q=e=>Number.isInteger(e)?e.toFixed(1):String(e),J=(e,t)=>Object.entries(t).flatMap(([t,n])=>typeof n==`number`?[`#define ${e}_${K(t)} ${n}`]:[]);function Y(e,t=[]){return Object.entries(e).flatMap(([e,n])=>{let r=[...t,K(e)];return typeof n==`number`?[`#define ${r.join(`_`)} (${q(n)})`]:Array.isArray(n)?[`#define ${r.join(`_`)} vec${n.length}(${n.map(q).join(`, `)})`]:typeof n==`object`&&n?Y(n,r):[]})}let X=e=>[...J(`KIND_SYMBOL`,_),...J(`KIND_EYE`,v),...J(`KIND_FINISH`,y),...Y(e)].join(`
`),Z=`#version 300 es
void main() { vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2)); gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); }`,et=e=>`#version 300 es
precision highp float;
precision highp int;
${X(e)}
uniform vec2 uResolution;
uniform float uTime, uTilt, uWobble, uStretchAngle, uCoreOpacity, uCoreScale, uAxis, uStage, uSolidity, uEyeGlow;
uniform vec2 uOffset, uStretch, uTurn, uCleavage, uRing, uFace, uPullAt, uPullVec;
uniform float uPullSpread, uPullFollow, uPullFace;
uniform vec3 uMembrane, uCore, uSymbolColor, uSymbolEnd, uLine, uEyeColor;
uniform sampler2D uSolid;
uniform int uSymbol, uFinish;
uniform vec4 uEyeA[2];
uniform vec3 uEyeB[2];
out vec4 outColor;
${G}
/** Depth of a cleavage furrow. It bites in from the rim and parts the core at the middle last. */
float furrow(float along, float t) { return mix(-3.0 * CORE_ROUNDING, CORE_GAP, smoothstep(1.0 - 1.5 * t, 1.5 - 1.5 * t, along)); }

/** One piece, two halves or four quarters inside an unchanging circle of radius 1. The furrows lie on a ball and turn with it. */
float dividing(vec2 p) {
  float r = length(p);
  vec2 held = p * min(1.0, 0.999 / max(r, 1e-4));
  vec2 q = abs(turn(unturnBall(vec3(held, sqrt(1.0 - dot(held, held))), uTurn).xy, -uAxis));
  return softMax(softMax(r - 1.0, furrow(q.y, uCleavage.x) - q.x, CORE_ROUNDING), furrow(q.x, uCleavage.y) - q.y, CORE_ROUNDING);
}

/** Zero on every meridian (x) and parallel (y) of a ball of radius 1. */
vec2 graticule(vec2 p) {
  vec3 ball = turnBall(vec3(p, sqrt(max(1.0 - dot(p, p), 0.0))), vec2(GLOBE_TILT, 0.0));
  return vec2(sin(GLOBE_MERIDIANS * (atan(ball.x, ball.z) - uTime * GLOBE_SPEED)), sin(PI * ball.y / GLOBE_PARALLELS));
}

/** Ink of the globe's lines. Dividing by the slope keeps them equally thick wherever the ball turns away. */
float globeLines(vec2 p) {
  float r = length(p), e = 0.004;
  if (r > 1.0) return 0.0;
  p *= min(1.0, (1.0 - 2.0 * e) / max(r, e));
  vec2 here = graticule(p), right = (graticule(p + vec2(e, 0.0)) - here) / e, up = (graticule(p + vec2(0.0, e)) - here) / e;
  vec2 away = abs(here) / max(vec2(length(vec2(right.x, up.x)), length(vec2(right.y, up.y))), 1e-3);
  float soft = GLOBE_LINE * 0.6;
  return max(cover(away.x - GLOBE_LINE, soft), cover(away.y - GLOBE_LINE, soft));
}

float symbol(vec2 p) {
  if (uSymbol == KIND_SYMBOL_QUESTION) {
    float hook = arc(turn(p - vec2(0.0, 0.3), 0.72), 0.34, 2.05, SYMBOL_LINE);
    return min(min(hook, segment(p, vec2(0.02, -0.2), vec2(0.06, -0.04), SYMBOL_LINE)), length(p - vec2(0.0, -0.66)) - 0.15);
  }
  if (uSymbol == KIND_SYMBOL_EXCLAMATION) return min(segment(p, vec2(0.0, 0.6), vec2(0.0, -0.1), SYMBOL_LINE), length(p - vec2(0.0, -0.6)) - 1.12 * SYMBOL_LINE);
  return min(segment(p, vec2(-0.48, 0.0), vec2(-0.14, -0.36), SYMBOL_LINE), segment(p, vec2(-0.14, -0.36), vec2(0.5, 0.38), SYMBOL_LINE));
}

/** A soft volume floating in the body: sharp at one end and dissolving into light at the other. */
void drawSymbol(inout vec4 image, vec2 p) {
  float far = smoothstep(-0.4, 0.75, dot(p, normalize(SYMBOL_FADE_TOWARDS)));
  layer(image, mix(uSymbolColor, uSymbolEnd, far), cover(symbol(p), mix(SYMBOL_SOFTNESS.x, SYMBOL_SOFTNESS.y, far * far)) * uCoreOpacity);
}

/** A turning ball in the symbol's colours, with pale lines. */
void drawGlobe(inout vec4 image, vec2 p) {
  float r = length(p), round = sqrt(max(1.0 - r * r, 0.0));
  vec3 ball = mix(uSymbolColor, uSymbolEnd, smoothstep(-0.8, 0.9, dot(p, normalize(SYMBOL_FADE_TOWARDS))));
  layer(image, mix(ball * mix(0.86, 1.0, round), uCore, globeLines(p) * mix(0.3, 0.95, round)), cover(r - 1.0, SYMBOL_SOFTNESS.x) * uCoreOpacity);
}

/** The core as a drawing, parting inside an unchanging circle. */
void drawFlatCore(inout vec4 image, vec2 p, float amount) {
  float d = dividing(p), e = 0.02;
  vec2 slope = vec2(dividing(p + vec2(e, 0.0)) - d, dividing(p + vec2(0.0, e)) - d) / e;
  // Shade gathers along the membranes, a little more underneath, so touching pieces stay apart.
  float shade = smoothstep(-CORE_SHADE_WIDTH, 0.0, d) * CORE_SHADE * (1.0 + 0.6 * dot(slope, vec2(-0.3, -0.95)));
  vec3 deep = saturate3(uCore, CORE_SHADE_SATURATION) * CORE_SHADE_BRIGHTNESS;
  // On a dark core shade would not show, so its edges catch the colour of the membrane instead.
  deep = mix(mix(uCore, uMembrane, 0.75), deep, smoothstep(0.1, 0.5, luminance(uCore)));
  layer(image, mix(uCore, deep, clamp(shade, 0.0, 1.0)), cover(d, CORE_SOFTNESS) * uCoreOpacity * CORE_OPACITY * amount);
}

/** The solid core seen through what is around it: out of focus, and behind a veil of the membrane's own colour. */
void drawSolidCore(inout vec4 image, vec2 q, vec2 p, float amount) {
  vec2 at = p / SOLID_PICTURE_VIEW * 0.5 + 0.5;
  vec4 core = textureLod(uSolid, at, 1.0) * 0.2;
  for (int i = 0; i < 8; i++) {
    float a = float(i) * PI * 0.25, reach = SOLID_HAZE * 0.5 / SOLID_PICTURE_VIEW * (i % 2 == 0 ? 1.0 : 0.55);
    core += textureLod(uSolid, at + vec2(cos(a), sin(a)) * reach, 1.0) * 0.1;
  }
  if (core.a > 0.0) layer(image, core.rgb / core.a * uCore, core.a * uCoreOpacity * SOLID_OPACITY * amount);
  layer(image, mix(uMembrane, vec3(1.0), SOLID_VEIL_WHITENESS * luminance(uMembrane)), mix(SOLID_VEIL_CENTER, SOLID_VEIL_RIM, dot(q, q)) * amount);
}

void drawCore(inout vec4 image, vec2 q) {
  // Clears the body first, so there is never an empty moment between the core and a symbol.
  if (uStage > 0.004) layer(image, uCore, uStage * SYMBOL_BACKDROP * (1.0 - smoothstep(0.45, 1.0, length(q))));
  // Symbols are slabs: side-on only their thickness is left, and from behind they are reversed.
  if (uSymbol != KIND_SYMBOL_NONE) {
    vec2 facing = vec2(cos(uTurn.y), cos(uTurn.x));
    q /= mix(vec2(-1.0), vec2(1.0), step(0.0, facing)) * max(abs(facing), 0.22);
  }
  if (uSymbol == KIND_SYMBOL_NONE) {
    vec2 p = (q - uFace * CORE_PARALLAX) / (CORE_RADIUS * uCoreScale);
    // One form comes in over the other before that one leaves, so the body is never empty.
    float flatness = min(1.0, 2.0 - 2.0 * uSolidity), solidity = min(1.0, 2.0 * uSolidity);
    if (flatness > 0.0) drawFlatCore(image, p, flatness);
    if (solidity > 0.0) drawSolidCore(image, q, p, solidity);
  } else {
    vec2 p = (q - SYMBOL_CENTER) / (SYMBOL_SIZE * uCoreScale);
    if (uSymbol == KIND_SYMBOL_GLOBE) { drawGlobe(image, p / GLOBE_RADIUS); return; }
    p.x /= cos(SYMBOL_SWAY.x * sin(uTime * SYMBOL_SWAY.y));
    drawSymbol(image, p);
  }
}

const vec2 EYE_HALF = vec2(EYE_WIDTH, EYE_HEIGHT);

float oval(vec2 p, vec2 r) { float k = length(p / r), g = length(p / (r * r)); return g > 0.0 ? k * (k - 1.0) / g : -r.x; }

/** \`p.x\` grows towards the other eye. a: size, lid, slope, cheek. b: shape, bend, openness. */
float eyeDistance(vec2 p, vec4 a, vec3 b) {
  int shape = int(b.x + 0.5);
  if (shape == KIND_EYE_ARC) return arc(vec2(p.x, p.y / b.z * b.y + 0.7 * EYE_ARC_RADIUS) / a.x, EYE_ARC_RADIUS, EYE_ARC_ANGLE, EYE_LINE) * a.x * b.z;
  if (shape == KIND_EYE_CHEVRON) {
    vec2 q = vec2(p.x, abs(p.y / b.z));
    return segment(q, vec2(-0.88, 0.6) * EYE_HALF, vec2(0.84 * EYE_WIDTH, 0.0), EYE_LINE) * b.z;
  }
  // What a lid or a cheek hides is given back as size, and the rest is centred: every expression reads as equally big.
  float hidden = clamp(1.0 - a.y, 0.0, 1.0);
  vec2 r = EYE_HALF * a.x * (1.0 + EYE_LID_GROWTH * hidden + EYE_CHEEK_GROWTH * a.w);
  vec2 q = vec2(p.x, p.y / b.z + r.y * (a.w * 0.5 - hidden * 0.5));
  float d = oval(q, r);
  if (hidden > 0.001) d = softMax(d, (q.y - r.y * a.y - a.z * q.x) / length(vec2(1.0, a.z)), EYE_ROUNDING);
  if (a.w > 0.001) d = softMax(d, EYE_HEIGHT - length(q - vec2(0.0, -r.y - EYE_HEIGHT + r.y * 1.3 * a.w)), EYE_ROUNDING);
  return d * b.z;
}

vec3 eyeColor(vec2 p) {
  float top = clamp(p.y / EYE_HEIGHT * 0.5 + 0.5, 0.0, 1.0);
  if (uFinish == KIND_FINISH_SATIN) return mix(uEyeColor, vec3(SATIN_SHEEN), SATIN_AMOUNT * top * top);
  if (uFinish == KIND_FINISH_GLOSSY) {
    vec3 c = mix(uEyeColor, uEyeColor * 2.0 + uMembrane * 0.3, pow(1.0 - top, 2.0));
    return mix(c, vec3(1.0), GLOSSY_OPACITY * cover(length((p - GLOSSY_SPOT) * vec2(1.0, 1.7)) - GLOSSY_RADIUS, 0.5 * GLOSSY_RADIUS));
  }
  return uEyeColor;
}

void drawEyes(inout vec4 image, vec2 q, float pixel) {
  for (int i = 0; i < 2; i++) {
    float side = i == 0 ? -1.0 : 1.0;
    vec2 center = uFace + vec2(side * EYE_GAP, 0.0);
    center *= min(1.0, EYE_LIMIT / max(length(center), 1e-4));
    // The face lies on a ball: away from the middle an eye is squeezed towards the rim.
    vec3 ball = turnBall(vec3(center, sqrt(1.0 - dot(center, center))), uTurn);
    if (ball.z <= 0.02) continue;   // on the far side
    center = ball.xy;
    float reach = length(center), squeeze = ball.z;
    vec2 outward = reach > 1e-4 ? center / reach : vec2(1.0, 0.0), d = q - center;
    vec2 p = outward * dot(d, outward) / squeeze + vec2(-outward.y, outward.x) * dot(d, vec2(-outward.y, outward.x));
    float eye = eyeDistance(vec2(-side * p.x, p.y), uEyeA[i], uEyeB[i]) * squeeze;
    // No light where a cheek covers the eye: it would look like a second eye underneath.
    float lit = mix(1.0, smoothstep(-0.1, 0.5, p.y / EYE_HEIGHT), smoothstep(0.0, 0.3, uEyeA[i].w));
    if (uEyeGlow > 0.0) layer(image, uEyeColor, uEyeGlow * lit * exp(-max(eye, 0.0) / EYE_GLOW_REACH));
    layer(image, eyeColor(p), cover(eye, pixel));
  }
}

/** The outline is never a perfect circle: slow waves with a whole number of lobes run around it. */
float outline(vec2 q) {
  float a = atan(q.y, q.x);
  return 1.0 + uWobble * (OUTLINE_TWO_LOBES * sin(2.0 * a + uTime * OUTLINE_SPEED.x) + OUTLINE_THREE_LOBES * sin(3.0 * a - uTime * OUTLINE_SPEED.y + 1.0));
}

/** Back of the membrane. Pale glass goes milky, dark glass stays dark. */
void drawInside(inout vec4 image, float r) { layer(image, mix(uMembrane, vec3(1.0), (INSIDE_WHITENESS - INSIDE_FALLOFF * r * r) * luminance(uMembrane)), INSIDE_OPACITY); }

/** Front of the membrane: clear in the middle, gathering colour where the ball turns away. */
void drawMembrane(inout vec4 image, vec2 q, float r) {
  float away = 1.0 - sqrt(max(1.0 - r * r, 0.0));
  float lit = 0.5 + 0.5 * dot(q, normalize(LIGHT));
  vec3 deep = saturate3(uMembrane, MEMBRANE_SATURATION) * MEMBRANE_BRIGHTNESS;
  layer(image, mix(deep, mix(uMembrane, vec3(1.0), MEMBRANE_LIT_WHITENESS), lit), smoothstep(MEMBRANE_START, 0.95, away) * MEMBRANE_OPACITY);
}

/** Two lights chasing each other just inside the rim. */
void drawRing(inout vec4 image, vec2 q, float r) {
  if (uRing.x < 0.004) return;
  float a = atan(q.y, q.x) + uRing.y, beam = pow(0.5 + 0.5 * cos(2.0 * a), 2.0);
  float band = smoothstep(RING_INNER, 0.93, r) * (1.0 - smoothstep(0.95, 1.0, r));
  layer(image, mix(uLine, uCore, 0.5 + 0.5 * cos(a)), uRing.x * band * (RING_BASE + RING_BEAM * beam));
}

void drawShine(inout vec4 image, vec2 q, float r) {
  float window = smoothstep(0.62, 0.97, dot(q / max(r, 1e-3), normalize(SHINE_DIRECTION)));
  layer(image, vec3(1.0), window * smoothstep(0.70, 0.82, r) * (1.0 - smoothstep(0.83, 0.93, r)) * SHINE_OPACITY);
  layer(image, vec3(1.0), SHINE_GLOW * exp(-dot(q - SHINE_GLOW_CENTER, q - SHINE_GLOW_CENTER) * SHINE_GLOW_TIGHTNESS));
}

/** How much a point goes along with the pull, \`d\` away from the pulled cheek: all of it at the cheek itself, and only a hair far from it. */
float pullWeight(vec2 d) { return uPullFollow + (1.0 - uPullFollow) * exp(-dot(d, d) / (2.0 * uPullSpread * uPullSpread)); }

/**
 * Where a point of the picture is drawn from, with the cheek pulled by \`pull\` from \`at\`. What is at \`at\` comes from
 * a little towards the pointer, and the body's own outline stretches out there instead of smearing. Found step by step:
 * the pull is held well under the weight's steepest, so the steps shrink and no point ever folds over another. The eyes
 * take the same pull scaled down, so they are drawn along without being wrung out of shape.
 */
vec2 unpull(vec2 p, vec2 at, vec2 pull) {
  vec2 q = p;
  if (dot(pull, pull) > 1e-12) {
    for (int i = 0; i < 5; i++) q = p - pull * pullWeight(q - at);
  }
  return q;
}

void main() {
  float unit = 2.0 * VIEW / min(uResolution.x, uResolution.y), pixel = unit * 0.75;
  // The body as it lies on the screen: leaned and tilted, then squashed or stretched.
  vec2 p = turn((gl_FragCoord.xy - 0.5 * uResolution) * unit - uOffset, uTilt);
  p = turn(turn(p, uStretchAngle) / uStretch, -uStretchAngle);
  // The cheek is pulled where the pointer is on the screen, so its place turns with the body's tilt.
  vec2 at = turn(uPullAt, uTilt), pull = turn(uPullVec, uTilt);
  vec2 q = unpull(p, at, pull);
  float edge = outline(q), r = length(q) / edge, inside = cover((r - 1.0) * edge, pixel);
  if (inside <= 0.0) { outColor = vec4(0.0); return; }
  vec4 image = vec4(0.0);
  drawInside(image, r);
  drawCore(image, q);
  drawRing(image, q, r);
  drawMembrane(image, q, r);
  drawShine(image, q, r);
  drawEyes(image, unpull(p, at, pull * uPullFace), pixel);
  outColor = image * inside;
}`,tt=e=>`#version 300 es
precision highp float;
${X(e)}
uniform vec3 uSplit, uPull, uTension, uRough, uMerge, uRound, uDrawn, uRipple, uDrift, uSlide;
uniform mat3 uSpin;
uniform vec2 uTurn;
out vec4 outColor;
${G}
float softMin(float a, float b, float k) { return -softMax(-a, -b, k); }

/** How far a torn edge strays from a straight line: one gentle curve, gone once the edge has drawn itself smooth. */
float bend(float along, float deep, float split, float rough, float seed) {
  return (SOLID_EDGE_WAVER.x * sin(2.6 * along + seed) + SOLID_EDGE_WAVER.y * sin(3.1 * deep + 1.7 * along + 1.3 * seed) * deep) * rough * smoothstep(0.0, 0.4, split);
}

/**
 * How deep inside a tear a point is. It starts at both ends, one a little ahead of the other, gapes behind its tip
 * and is held together by a neck in the middle that thins out and lets go.
 * side: 1 or -1, the side the point belongs to. state: split, tension, pull, rough.
 */
float tear(float across, float along, float deep, float side, float depth, vec4 state, float merge, float seed) {
  float split = state.x, rough = state.w;
  float c = across - bend(along, deep, split, rough, seed);
  // Seen from the side the tip is round, not a straight edge through the whole body.
  float behind = sqrt(along * along + 0.1 * deep * deep) * (along > 0.0 ? 1.0 : SOLID_EDGE_LAG) - 1.0 + 1.5 * split;
  float width = CORE_GAP + state.y * (SOLID_EDGE_PART + SOLID_EDGE_GAPE * smoothstep(0.0, 0.95, behind) * (0.25 + 0.75 * abs(along)));
  // Two drops that touch: a neck in the middle, and round shoulders that still stand apart at the rim.
  width += merge * SOLID_JOIN_SHOULDER * smoothstep(0.0, 1.0, behind) * behind;
  float open = mix(-3.0 * CORE_ROUNDING, width, smoothstep(0.0, 0.5, behind)) - side * c;
  if (state.z > 0.001) {
    float left = clamp(1.0 - state.z / SOLID_NECK_LIFE, 0.0, 1.0);
    float neck = length(vec2(along - SOLID_NECK_LEAN * c, 0.55 * deep)) - SOLID_NECK_THICKNESS * left * (0.35 + 0.65 * left) - SOLID_NECK_FLARE * c * c;
    // It fades out of the blend as it goes, so nothing is left hanging when it lets go.
    open = mix(open, softMin(open, neck + max(depth, 0.0) * 1.2, SOLID_NECK_SOFTNESS), smoothstep(0.0, 0.08, left));
  }
  return open;
}

/** Where a piece has floated to. Both sides of a furrow drift apart and slide along each other, and every piece strays a little by itself. */
vec3 adrift(vec3 side) {
  vec3 x = vec3(uDrift.x, uSlide.y, uSlide.z), y = vec3(uSlide.x, uDrift.y, uDrift.z), z = vec3(uDrift.y, uDrift.x, uSlide.x);
  return side * uRound * (SOLID_DROP_APART + SOLID_DROP_WANDER * uDrift)
    + SOLID_DROP_SLIDE * (side.x * uRound.x * vec3(0.0, x.yz) + side.y * uRound.y * vec3(y.x, 0.0, y.z) + side.z * uRound.z * vec3(z.xy, 0.0))
    + SOLID_DROP_STRAY * (side.x * side.y * min(uRound.x, uRound.y) * x.zxy + side.y * side.z * min(uRound.y, uRound.z) * y.yzx + side.z * side.x * min(uRound.z, uRound.x) * z);
}

/** Draws a piece towards the ball that holds as much: a half, a quarter or an eighth of the whole, around its own middle. */
float gather(float d, vec3 p, vec3 side, vec3 cut, float amount) {
  return amount > 0.0 ? mix(d, length(p - side * cut * 0.375) - exp2(-(cut.x + cut.y + cut.z) / 3.0), amount * SOLID_DROP_ROUNDNESS) : d;
}

float solid(vec3 p) {
  p = unturnBall(p, uTurn) * uSpin;
  // Drawn out along one way it gets thinner the other two, so there is always as much of it.
  vec3 body = vec3(turn(p.xy, -SOLID_AXIS), p.z) * exp(-1.35 * uDrawn + 0.45 * (uDrawn.x + uDrawn.y + uDrawn.z));
  // Every point belongs to the piece on its side of the furrows, wherever that has floated to.
  vec3 edge = body - vec3(
    bend(body.y, body.z, uSplit.x, uRough.x, SOLID_EDGE_SEEDS.x), bend(body.x, body.z, uSplit.y, uRough.y, SOLID_EDGE_SEEDS.y), bend(body.x, body.y, uSplit.z, uRough.z, SOLID_EDGE_SEEDS.z));
  vec3 side = mix(vec3(-1.0), vec3(1.0), step(0.0, edge));
  body -= adrift(side);
  vec3 square = body * body;
  float reach = dot(square, vec3(1.0));
  vec3 cosine = square / max(reach, 1e-4), four = 8.0 * cosine * cosine - 8.0 * cosine + 1.0;
  float ball = sqrt(reach) - 1.0 - min(reach, 1.2) * dot(uRipple, four + 0.45 * (2.0 * cosine - 1.0));
  if (uSplit.x + uSplit.y + uSplit.z < 0.001 || ball > 0.35) return ball;
  float depth = ball + 0.06, d = ball;
  vec3 rounding = mix(vec3(CORE_ROUNDING), vec3(SOLID_JOIN_ROUNDING), uMerge);
  if (uSplit.x > 0.0) {
    d = softMax(d, tear(body.x, body.y, body.z, side.x, depth, vec4(uSplit.x, uTension.x, uPull.x, uRough.x), uMerge.x, SOLID_EDGE_SEEDS.x), rounding.x);
    d = gather(d, body, side, vec3(uRound.x, 0.0, 0.0), uRound.x);
  }
  if (uSplit.y > 0.0) {
    d = softMax(d, tear(body.y, body.x, body.z, side.y, depth, vec4(uSplit.y, uTension.y, uPull.y, uRough.y), uMerge.y, SOLID_EDGE_SEEDS.y), rounding.y);
    d = gather(d, body, side, vec3(uRound.xy, 0.0), uRound.y);
  }
  if (uSplit.z > 0.0) {
    d = softMax(d, tear(body.z, body.x, body.y, side.z, depth, vec4(uSplit.z, uTension.z, uPull.z, uRough.z), uMerge.z, SOLID_EDGE_SEEDS.z), rounding.z);
    d = gather(d, body, side, uRound, uRound.z);
  }
  // The piece next door may be nearer than this one, so no step may lead far across a furrow.
  vec3 across = abs(edge) + 4.0 * step(uRound, vec3(0.0));
  return d > 0.0 ? min(d, 0.06 + min(across.x, min(across.y, across.z))) : d;
}

vec3 solidNormal(vec3 p) {
  vec2 e = vec2(0.002, -0.002);
  return normalize(e.xyy * solid(p + e.xyy) + e.yyx * solid(p + e.yyx) + e.yxy * solid(p + e.yxy) + e.xxx * solid(p + e.xxx));
}

/** Light let through, softened by how narrowly it passes. */
float solidShadow(vec3 p, vec3 light) {
  float s = 1.0, t = 0.03;
  for (int i = 0; i < 8 && s > 0.01 && t < 1.6; i++) {
    float d = solid(p + light * t);
    s = min(s, 7.0 * d / t);
    t += clamp(d, 0.05, 0.24);
  }
  return clamp(s, 0.0, 1.0);
}

/** A white core under its own light. */
vec4 drawSolid(vec2 uv) {
  // The walk starts where a ball as large as the picture begins, and ends where it ends.
  float room = SOLID_PICTURE_VIEW * SOLID_PICTURE_VIEW - dot(uv, uv);
  if (room <= 0.0) return vec4(0.0);
  float front = sqrt(room), z = front, d = 1.0;
  for (int i = 0; i < 64; i++) {
    d = solid(vec3(uv, z));
    if (d < 0.003 || z < -front) break;
    z -= d * 0.78;
  }
  if (d > 0.02) return vec4(0.0);
  vec3 p = vec3(uv, z), n = solidNormal(p), key = normalize(SOLID_LIGHT_KEY);
  float open = clamp(0.62 * clamp(solid(p + n * 0.08) / 0.08, 0.0, 1.0) + 0.42 * clamp(solid(p + n * 0.22) / 0.22, 0.0, 1.0), 0.0, 1.0);
  float light = max((dot(n, key) + SOLID_LIGHT_WRAP) / (1.0 + SOLID_LIGHT_WRAP), 0.0) * mix(1.0 - SOLID_LIGHT_SHADOW, 1.0, solidShadow(p + n * 0.01, key));
  vec3 color = mix(mix(SOLID_LIGHT_DARK, SOLID_LIGHT_HALF, smoothstep(0.0, 0.55, light)), vec3(1.0), smoothstep(0.42, 0.9, light)) * mix(SOLID_LIGHT_HOLLOW, vec3(1.0), open);
  color += (SOLID_LIGHT_FILL * max(dot(n, normalize(SOLID_LIGHT_FILL_FROM)), 0.0) + SOLID_LIGHT_RIM * pow(1.0 - max(n.z, 0.0), 3.0)) * open;
  color += SOLID_LIGHT_GLINT * pow(max(dot(n, normalize(key + vec3(0.0, 0.0, 1.0))), 0.0), 60.0);
  // The deeper, the more of what it floats in lies in front of it.
  return vec4(mix(min(color, 1.0), SOLID_MIST_COLOR, mix(SOLID_MIST_BACK, SOLID_MIST_FRONT, clamp(z * 0.5 + 0.5, 0.0, 1.0))), 1.0);
}

void main() { outColor = drawSolid((gl_FragCoord.xy / SOLID_PICTURE_SIZE * 2.0 - 1.0) * SOLID_PICTURE_VIEW); }`;var nt=class{#e;#t;#n;#r;#i;#a=null;#o=[0,0];constructor(e,t){this.#e=e,this.#t=t.solid.picture.size,this.#n=new W(e,Z,tt(t)),this.#r=e.createTexture(),this.#i=e.createFramebuffer(),e.bindTexture(e.TEXTURE_2D,this.#r),e.texStorage2D(e.TEXTURE_2D,Math.floor(Math.log2(this.#t))+1,e.RGBA8,this.#t,this.#t),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MIN_FILTER,e.LINEAR_MIPMAP_LINEAR),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_WRAP_S,e.CLAMP_TO_EDGE),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_WRAP_T,e.CLAMP_TO_EDGE),e.bindFramebuffer(e.FRAMEBUFFER,this.#i),e.framebufferTexture2D(e.FRAMEBUFFER,e.COLOR_ATTACHMENT0,e.TEXTURE_2D,this.#r,0),e.bindFramebuffer(e.FRAMEBUFFER,null)}get isReady(){return this.#n.isReady}draw(e,t){let n=this.#e;if(n.bindTexture(n.TEXTURE_2D,this.#r),e===this.#a&&t[0]===this.#o[0]&&t[1]===this.#o[1])return;this.#a=e,this.#o=t,n.bindFramebuffer(n.FRAMEBUFFER,this.#i),n.viewport(0,0,this.#t,this.#t);let r=this.#n;r.use(),r.vec3(`uSplit`,e.split),r.vec3(`uPull`,e.pull),r.vec3(`uTension`,e.tension),r.vec3(`uRough`,e.rough),r.vec3(`uMerge`,e.merge),r.vec3(`uRound`,e.round),r.vec3(`uDrawn`,e.stretch),r.vec3(`uRipple`,e.ripple),r.vec3(`uDrift`,e.drift),r.vec3(`uSlide`,e.slide),r.mat3(`uSpin`,e.spin),r.vec2(`uTurn`,t),n.drawArrays(n.TRIANGLES,0,3),n.bindFramebuffer(n.FRAMEBUFFER,null),n.generateMipmap(n.TEXTURE_2D)}dispose(){this.#n.dispose(),this.#e.deleteTexture(this.#r),this.#e.deleteFramebuffer(this.#i)}},rt=class extends Error{constructor(){super(`WebGL2 is not available`),this.name=`WebGlUnavailableError`}},Q=class{#e;#t;#n;#r;#i=null;#a=!1;constructor(e,t=E){let n=e.getContext(`webgl2`,{alpha:!0,premultipliedAlpha:!0,antialias:!1,depth:!1});if(!n)throw new rt;this.#e=n,this.#t=t,this.#n=new W(n,Z,et(t)),this.#r=n.createVertexArray()}draw(e){let t=this.#e;if(t.isContextLost())return!1;let{body:n,colors:r,core:i,ring:a,face:o}=e,s=i.solidity>0&&i.symbol===0;s&&(this.#i??=new nt(t,this.#t));let c=s&&this.#i.isReady;if(!this.#n.isReady||s&&!c&&!this.#a)return!1;this.#a=!0,t.bindVertexArray(this.#r),c&&this.#i.draw(i.tearing,n.turn),t.viewport(0,0,t.drawingBufferWidth,t.drawingBufferHeight);let l=this.#n;return l.use(),l.vec2(`uResolution`,[t.drawingBufferWidth,t.drawingBufferHeight]),l.float(`uTime`,e.time),l.vec2(`uOffset`,n.offset),l.vec2(`uStretch`,n.stretch),l.float(`uStretchAngle`,n.stretchAngle),l.vec2(`uPullAt`,n.pull.at),l.vec2(`uPullVec`,n.pull.vec),l.float(`uPullSpread`,n.pull.spread),l.float(`uPullFollow`,n.pull.follow),l.float(`uPullFace`,n.pull.face),l.float(`uTilt`,n.tilt),l.vec2(`uTurn`,n.turn),l.float(`uWobble`,n.wobble),l.vec3(`uMembrane`,r.membrane),l.vec3(`uCore`,r.core),l.vec3(`uSymbolColor`,r.symbol),l.vec3(`uSymbolEnd`,r.symbolEnd),l.vec3(`uLine`,r.line),l.vec3(`uEyeColor`,r.eye),l.int(`uSymbol`,i.symbol),l.float(`uCoreOpacity`,i.opacity),l.float(`uCoreScale`,i.scale),l.vec2(`uCleavage`,i.cleavage),l.float(`uAxis`,i.axis),l.float(`uStage`,i.stage),l.float(`uSolidity`,s&&!c?0:i.solidity),l.vec2(`uRing`,[a.strength,a.phase]),l.vec2(`uFace`,o.center),l.int(`uFinish`,o.finish),l.float(`uEyeGlow`,o.glow),l.vec4s(`uEyeA`,o.eyes.flatMap(e=>[e.size,e.lid,e.slope,e.cheek])),l.vec3s(`uEyeB`,o.eyes.flatMap(e=>[e.shape,e.bend,e.open])),t.drawArrays(t.TRIANGLES,0,3),!0}dispose(){this.#n.dispose(),this.#i?.dispose(),this.#e.deleteVertexArray(this.#r)}},it=class{canvas;#e;#t;#n;#r;#i=new AbortController;#a;#o;#s=!1;#c=!0;#l;#u=0;#d=null;#f=null;constructor(e,{theme:t=P,maxPixelRatio:n=2,onShown:r,...i}={}){this.canvas=e,this.#e=t,this.#l=r,this.#t=n,this.#n=new de(t,1+Math.floor(Math.random()*1e6)),this.#r=new Q(e,t.look),this.update(i);let{signal:a}=this.#i,o=window.matchMedia(`(prefers-reduced-motion: reduce)`);this.#n.setReducedMotion(o.matches),o.addEventListener(`change`,()=>this.#n.setReducedMotion(o.matches),{signal:a}),window.addEventListener(`pointermove`,e=>this.#m(e),{signal:a,passive:!0}),document.documentElement.addEventListener(`pointerleave`,()=>this.#n.lookAt(null),{signal:a}),document.addEventListener(`visibilitychange`,()=>this.#b(),{signal:a}),e.addEventListener(`webglcontextlost`,e=>e.preventDefault(),{signal:a}),e.addEventListener(`webglcontextrestored`,()=>{this.#r=new Q(e,t.look)},{signal:a}),e.addEventListener(`pointerdown`,e=>this.#h(e),{signal:a}),e.addEventListener(`pointermove`,e=>this.#g(e),{signal:a}),e.addEventListener(`pointerup`,e=>this.#_(e),{signal:a}),e.addEventListener(`pointercancel`,e=>this.#_(e),{signal:a}),e.addEventListener(`lostpointercapture`,e=>this.#_(e),{signal:a}),this.#a=new ResizeObserver(()=>this.#v()),this.#a.observe(e),this.#o=new IntersectionObserver(e=>{this.#c=e.at(-1)?.isIntersecting??!0,this.#b()}),this.#o.observe(e),this.#v(),this.#b()}get mood(){return this.#n.mood}set mood(e){this.#n.setMood(e)}update(e){e.mood!==void 0&&this.#n.setMood(e.mood),e.expression!==void 0&&this.#n.setExpression(e.expression),e.palette!==void 0&&this.#n.setPalette(e.palette),e.eyeFinish!==void 0&&this.#n.setEyeFinish(e.eyeFinish),e.coreForm!==void 0&&this.#n.setCoreForm(e.coreForm),e.pressed!==void 0&&this.#n.setPressed(e.pressed),e.followPointer!==void 0&&(this.#s=e.followPointer,e.followPointer||this.#n.lookAt(null))}lookAt(e){this.#n.lookAt(e&&this.#p(e.x,e.y))}play(e){this.#n.play(e)}setVoiceLevel(e){this.#n.setVoiceLevel(e)}copyTo(e,t=.08){this.#r.draw(this.#n.frame());let{width:n,height:r}=this.canvas,i=Math.min(n,r)*(1+t)/this.#e.look.view;e.clearRect(0,0,e.canvas.width,e.canvas.height),e.drawImage(this.canvas,(n-i)/2,(r-i)/2,i,i,0,0,e.canvas.width,e.canvas.height)}destroy(){cancelAnimationFrame(this.#u),this.#i.abort(),this.#a.disconnect(),this.#o.disconnect(),this.#r.dispose()}#p(e,t){let n=this.canvas.getBoundingClientRect(),r=Math.max(Math.min(n.width,n.height)/2/this.#e.look.view,1);return[(e-n.left-n.width/2)/r,(n.top+n.height/2-t)/r]}#m(e){this.#s&&this.#n.lookAt(this.#p(e.clientX,e.clientY))}#h(e){if(this.#f!==null||e.pointerType===`mouse`&&e.button!==0)return;let t=this.canvas.getBoundingClientRect(),n=Math.max(Math.min(t.width,t.height)/2/this.#e.look.view,1);this.#f={pointer:e.pointerId,origin:this.#p(e.clientX,e.clientY),from:[e.clientX,e.clientY],radius:n,pulling:!1};try{this.canvas.setPointerCapture(e.pointerId)}catch{}this.#n.grab(this.#f.origin)}#g(e){let t=this.#f;if(t===null||t.pointer!==e.pointerId)return;let n=e.clientX-t.from[0],r=e.clientY-t.from[1],i=Math.hypot(n,r);if(!t.pulling&&i<5)return;t.pulling=!0;let a=i>0?(i-5)/i:0;this.#n.dragTo([t.origin[0]+n*a/t.radius,t.origin[1]-r*a/t.radius])}#_(e){let t=this.#f;t!==null&&t.pointer===e.pointerId&&(this.#f=null,this.canvas.hasPointerCapture(e.pointerId)&&this.canvas.releasePointerCapture(e.pointerId),this.#n.releasePull())}#v(){let e=Math.min(window.devicePixelRatio||1,this.#t),t=Math.max(1,Math.round(this.canvas.clientWidth*e)),n=Math.max(1,Math.round(this.canvas.clientHeight*e));this.canvas.width!==t&&(this.canvas.width=t),this.canvas.height!==n&&(this.canvas.height=n),this.#y()}#y(){this.#r.draw(this.#n.frame())&&(this.#l?.(),this.#l=void 0)}#b(){cancelAnimationFrame(this.#u),this.#d=null,this.#c&&document.visibilityState===`visible`&&!this.#i.signal.aborted&&(this.#u=requestAnimationFrame(this.#x))}#x=e=>{this.#n.step(this.#d===null?0:(e-this.#d)/1e3),this.#d=e,this.#y(),this.#u=requestAnimationFrame(this.#x)}};let at=/* @__PURE__ */ function(e){return e.Mood=`mood`,e.Expression=`expression`,e.Palette=`palette`,e.Membrane=`membrane`,e.Core=`core`,e.EyeFinish=`eye-finish`,e.CoreForm=`core-form`,e.FollowPointer=`follow-pointer`,e.Pressed=`pressed`,e}({}),$=(e,t,n)=>Object.values(e).find(e=>e===t)??n;document.createElement(`canvas`).getContext(`webgl2`)&&function(e,t=P){if(customElements.get(e))return;class n extends HTMLElement{static observedAttributes=Object.values(at);#e=null;get avatar(){return this.#e}connectedCallback(){let e=this.shadowRoot??this.attachShadow({mode:`open`}),n=document.createElement(`canvas`),r=document.createElement(`style`);r.textContent=`:host{display:inline-block;aspect-ratio:1;touch-action:none;user-select:none;-webkit-user-select:none}canvas{display:block;width:100%;height:100%;touch-action:none;user-select:none;-webkit-user-select:none}`,e.replaceChildren(r,n),this.hasAttribute(`role`)||this.setAttribute(`role`,`img`),this.#e=new it(n,{...this.#t(),theme:t})}disconnectedCallback(){this.#e?.destroy(),this.#e=null}attributeChangedCallback(){this.#e?.update(this.#t())}#t(){let{defaults:e}=t,n=t.palettes[$(g,this.getAttribute(`palette`),e.palette)];return{mood:$(f,this.getAttribute(`mood`),e.mood),expression:$(p,this.getAttribute(`expression`),e.expression),eyeFinish:$(m,this.getAttribute(`eye-finish`),e.eyeFinish),coreForm:$(h,this.getAttribute(`core-form`),e.coreForm),followPointer:this.hasAttribute(`follow-pointer`),pressed:this.hasAttribute(`pressed`),palette:{membrane:this.#n(`membrane`)??n.membrane,core:this.#n(`core`)??n.core}}}#n(e){let t=this.getAttribute(e);return t!==null&&s(t)?t:null}}customElements.define(e,n)}(`agent-avatar`)})();