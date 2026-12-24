// Visuels extraits sans modification de l'artifact « Visuels pour Launchpad ».
// Chaque visuel : [nom, description, (x, y, t) => [r, v, b]] ; x et y de 0 à 8, t en secondes, couleurs de 0 à 1 (à borner).
const {sin,cos,floor,max,min,abs,hypot,exp,PI}=Math;
const cl=v=>max(0,min(1,v)),mix=(a,b,k)=>a.map((v,i)=>v+(b[i]-v)*k),mul=(c,k)=>c.map(v=>v*k),add=(a,b)=>a.map((v,i)=>v+b[i]);
const hx=s=>[1,3,5].map(i=>parseInt(s.substr(i,2),16)/255);
const O=[0,0,0];
const hash=(x,y)=>{const s=sin(x*127.1+y*311.7)*43758.5453;return s-floor(s)};
const noise=(x,y)=>{const a=floor(x),b=floor(y),f=x-a,g=y-b,u=f*f*(3-2*f),v=g*g*(3-2*g),h=hash;
 return (h(a,b)*(1-u)+h(a+1,b)*u)*(1-v)+(h(a,b+1)*(1-u)+h(a+1,b+1)*u)*v};
const ramp=(stops,v)=>{v=cl(v)*(stops.length-1);const i=min(stops.length-2,floor(v));return mix(stops[i],stops[i+1],v-i)};
const hsv=(h,s,v)=>[5,3,1].map(n=>{const k=(n+h*6)%6;return v-v*s*max(0,min(k,4-k,1))});
// Pixel art : lignes de 8 caractères, posées sur la grille (la rangée 0 est celle des boutons du haut)
const px=(rows,x,y)=>x<8&&y>0?rows[y-1][x]:'.';
const FEU=['#000000','#3a0400','#a81400','#ff4a00','#ff9a10','#ffe070'].map(hx);
const INV=[['...XX...','..XXXX..','.XXXXXX.','XX.XX.XX','XXXXXXXX','..X..X..','.X.XX.X.','X.X..X.X'],
 ['...XX...','..XXXX..','.XXXXXX.','XX.XX.XX','XXXXXXXX','.X.XX.X.','X......X','.X....X.']];
const COEUR=['.XX..XX.','XHXXXXXX','XHXXXXXX','XXXXXXXX','.XXXXXX.','..XXXX..','...XX...','........'];
const CHAT=['X......X','XR....RX','XXSXXSXX','XEXXXXEX','XEXXXXEX','XWWNNWWX','XWWWWWWX','.XXWWXX.'];
const SAPIN=['...EE...','...GG...','..GGGG..','...GG...','..GGGG..','.GGGGGG.','GGGGGGGG','...TT...'];
const MAISON=['...RR...','..RRRR..','.RRRRRR.','RRRRRRRR','.M1MM2M.','.MMMMMM.','.M3PP4M.','.MMPPMM.'];
const MON=[['RRRRRWBB','RRRRRWBB','RRRRRWWW','RRRRRWWW','RRRRRWYY','WWWWWWYY','BBWWWWWW','BBWWWKRR'],
 ['YYWWWWBB','YYWWWWBB','WWWRRRRR','WWWRRRRR','BBBRRRRR','BBBRRRRR','BBBWWWYY','WWKWWWYY'],
 ['WWBBBBBR','WWBBBBBR','YYBBBBBW','YYBBBBBW','YYWWWWWW','WWWWKWRR','RWWWWWRR','RWWYYYRR']];
const MC={R:hx('#f01408'),B:hx('#0838e8'),Y:hx('#ffb800'),W:hx('#c8c0b0'),K:O};
const DIG=['111101101101111','010110010010111','111001111100111','111001111001111','101101111001001','111100111001111','111100111101111','111001010010010','111101111101111','111101111001111'];
const SOLEIL=['X..XX..X','.X....X.','...XX...','X.XXXX.X','X.XXXX.X','...XX...','.X....X.','X..XX..X'];
const NUAGE=['..CCC...','.CCCCCC.','CCCCCCCC','CCCCCCCC'];

// Chiffres 3x4 pour afficher heures et minutes ensemble
const D4=['111101101111','010110010010','110001010111','111011001111','101101111001','111110001110','100111101111','111001010010','111111101111','111101111001'];
const HO=[1,.38,.02],MI=[.05,.4,1],now=()=>{const d=new Date;return[d.getHours(),d.getMinutes(),d.getSeconds()]};
const V=[
['Horloges','Quatre façons d’afficher la même heure, celle de ton téléphone ou de ton ordinateur. Les heures sont toujours en orange et les minutes en bleu.',[
 ['Heure et jauge','L’heure en grand et, dessous, une jauge qui gagne un pad toutes les 5 minutes. Six pads allumés veulent dire « et demie ». Rien ne bouge, mais les minutes sont approximatives.',(x,y,t)=>{const [h,m]=now();if(x>7||y<1)return O;if(y<6){if(x>6||x==3)return O;return DIG[x<3?floor(h/10):h%10][(y-1)*3+x%4]=='1'?HO:O}if(y==6||x<1||x>6)return O;return (y-7)*6+x-1<floor(m/5)?MI:[.015,.035,.09]}],
 ['Heure défilante','L’heure passe de droite à gauche comme sur un panneau lumineux. Les chiffres sont grands, mais il faut attendre le passage.',(x,y,t)=>{const g=y-2;if(x>7||g<0||g>4)return O;const [h,m]=now(),p=x+floor(t*4)%26-8;if(p<0||p>16)return O;if(p==8)return g==1||g==3?[.8,.8,.8]:O;const q=p<8?p:p-10;if(q<0||q%4==3)return O;const v=p<8?h:m;return DIG[q<4?floor(v/10):v%10][g*3+q%4]=='1'?(p<8?HO:MI):O}],
 ['Heure complète','Les quatre chiffres en même temps : les heures en haut, les minutes en bas. C’est exact, mais les chiffres sont tassés et demandent un peu d’habitude.',(x,y,t)=>{if(x>7||y<1||x==3||x==4)return O;const [h,m]=now(),b=y>4,v=b?m:h,n=x<3?floor(v/10):v%10;return D4[n][(y-1)%4*3+(x<3?x:x-5)]=='1'?(b?MI:HO):O}],
 ['En alternance','La version d’origine : d’abord les heures en orange, puis les minutes en bleu, toutes les 2,5 secondes. Le trait du haut compte les secondes.',(x,y,t)=>{const d=new Date,m=floor(t/2.5)%2,v=m?d.getMinutes():d.getHours(),c=m?[.05,.4,1]:[1,.38,.02];if(y==0&&x<8)return x<=d.getSeconds()/7.5?mul(c,.75):O;const g=y-2;if(g<0||g>4||x>6||x==3)return O;const n=x<3?floor(v/10):v%10;return DIG[n][g*3+x%4]=='1'?c:O}]]],
['Ambiances','Des lumières lentes, à laisser tourner toute la soirée.',[
 ['Feu de cheminée','Des flammes qui montent du bas de la grille et ne se répètent jamais. Le plus chaleureux dans une pièce sombre.',(x,y,t)=>ramp(FEU,noise(x*.75,y*.55+t*2)*.75+noise(x*.35+9,t*.9+y*.2)*.4+(y-5.6)/6.5)],
 ['Aurore boréale','Un rideau vert qui ondule, avec des reflets violets en haut et un ciel nocturne derrière.',(x,y,t)=>{const c=4+1.5*sin(x*.55+t*.45)+.9*sin(x*.95-t*.3),d=y-c,v=(d<0?exp(-d*d/7):exp(-d*d/1.1))*(.65+.35*sin(x*1.3+t*.9));return add([.005,.015,.06],mul(mix([.02,1,.4],[.5,.08,.85],cl(-d/3.5)),v))}],
 ['Lampe à lave','Des bulles orange qui montent, fusionnent et se séparent sur un fond grenat.',(x,y,t)=>{let s=0;for(let i=0;i<5;i++){const a=4+2.6*sin(t*.17*(1+i*.13)+i*2.4),b=4+4.2*sin(t*.23*(1+i*.17)+i*1.7);s+=(1.5+i%3*.6)/(hypot(x-a,y-b)**2+.7)}return ramp([hx('#1c0014'),hx('#4a0018'),hx('#ff2a00'),hx('#ff7a00'),hx('#ffb030')],(s-.35)/1.7)}],
 ['Océan','Des vagues turquoise qui avancent, avec une ligne d’écume sur chaque crête.',(x,y,t)=>{const s=sin(y*1.05+sin(x*.6+t*.5)*.9-t*.9),p=max(0,s);return add(add([0,.03,.2],mul([0,.42,.5],p)),mul([.6,.55,.4],p**9))}],
 ['Coucher de soleil','Le soleil descend vers la mer et le ciel passe de l’orange au violet. Il pourrait suivre le vrai coucher du soleil.',(x,y,t)=>{const k=.5-.5*cos(t*.16),sy=1.8+k*5.4;if(y>6){const r=exp(-((x-4)**2)/(1.5+(y-6)))*(.6+.4*sin(t*2.2+y*2+x));return add(mix([.03,.08,.28],[.05,.01,.14],k),mul([1,.35,.05],r*(1-k*.45)))}
  const sky=mix(mix([.12,.18,.55],[.12,.02,.25],k),mix([1,.42,.1],[.75,.1,.14],k),(y/6)**1.4),d=hypot(x-4,y-sy);return mix(mul(sky,.75),[1,.72,.16],cl(2.4-d))}],
 ['Nuit étoilée','Un croissant de lune, des étoiles qui scintillent et une étoile filante de temps en temps.',(x,y,t)=>{const m=cl(2.5-hypot(x-5.6,y-2.4)),n=cl(2.4-hypot(x-4.5,y-1.7));let c=add([.004,.01,.055],mul([1,.85,.5],cl(m-n)));const h=hash(x+3,y+7);if(h>.74&&m<.1)c=add(c,mul(h>.88?[1,.8,.55]:[.7,.8,1],.12+.75*(.5+.5*sin(t*(.6+h)+h*90))**3));const q=t%9*9,d=abs((x-y)+3),l=q-(x+y);if(d<1&&l>0&&l<4)c=add(c,mul([.8,.9,1],1-l/4));return c}],
 ['Aplats de couleurs','Trois compositions inspirées de Mondrian qui se succèdent en fondu. Les joints noirs entre les pads font le quadrillage.',(x,y,t)=>{const p=t/7,i=floor(p),k=cl((p-i-.8)*5),f=n=>x==8||y==0?mul(MC.W,.35):MC[MON[n%3][y-1][x]];return mix(f(i),f(i+1),k)}],
 ['Arc-en-ciel','Toutes les couleurs glissent en diagonale, très lentement.',(x,y,t)=>hsv((x*.05+y*.045+.06*sin(x*.6+t*.4)+t*.045+1)%1,.95,.95)]]],
['Pixel art','Des dessins nets, lisibles de loin même en plein jour.',[
 ['Cœur','Il bat doucement et le contour de l’appareil s’illumine à chaque pulsation.',(x,y,t)=>{const p=t*1.05%1,b=exp(-(((p-.12)/.07)**2))+.7*exp(-(((p-.36)/.08)**2)),c=px(COEUR,x,y);if(c=='.')return x==8||y==0?mul([.7,0,.06],b*.7):O;return c=='H'?[1,.3+.2*b,.4]:mul([1,.01,.07],.5+.5*b)}],
 ['Envahisseur','Le petit extraterrestre des bornes d’arcade, qui agite les pattes et change de couleur.',(x,y,t)=>px(INV[floor(t*1.6)%2],x,y)=='X'?hsv((t*.03+.33)%1,1,1):O],
 ['Chat','Un chat roux qui cligne des yeux et surveille ton bureau.',(x,y,t)=>{const c=px(CHAT,x,y),b=t%4.2<.22;return{'.':O,X:[1,.3,0],R:[1,.18,.25],S:[.55,.1,0],W:[1,.72,.45],N:[1,.12,.25],E:b?[.45,.08,0]:y==4?[.5,1,.1]:[.05,.6,.05]}[c]}],
 ['Sapin de Noël','Une guirlande qui clignote et de la neige tout autour. De saison en ce moment.',(x,y,t)=>{const c=px(SAPIN,x,y);if(c=='E')return mul([1,.75,.1],.75+.25*sin(t*3));if(c=='T')return[.35,.12,.02];if(c=='G'){const h=hash(x*3+1,y*5);if(h>.62){const k=.5+.5*sin(t*2+h*70);return mix([0,.3,.05],[[1,.02,.02],[1,.6,0],[.1,.3,1]][floor(h*100)%3],k)}return[0,.38,.06]}
  const f=(y-t*1.1*(.7+hash(x,2)*.6)+hash(x,5)*9)%9;const d=(f+9)%9;return d<1?mul([.6,.75,1],.65*(1-abs(d-.5))):[.004,.008,.03]}]]],
['Visuels utiles','Ils décorent et donnent une information. La météo, la maison et le fantôme montrent des exemples, que Home Assistant remplacerait par tes données.',[
 ['Météo','Soleil, pluie ou neige selon le temps dehors. La colonne de droite sert de thermomètre.',(x,y,t)=>{const m=floor(t/5)%3;if(x==8)return y>0&&9-y<=[6,4,2][m]?[[1,.3,0],[.1,.7,.6],[.1,.35,1]][m]:O;if(y==0)return O;const g=y-1;if(m==0)return SOLEIL[g][x]=='X'?mul([1,.68,.05],g>1&&g<6&&x>1&&x<6?1:.55+.45*sin(t*2.2)):[0,.05,.16];
  if(g<4)return NUAGE[g][x]=='C'?(m==1?[.3,.38,.5]:[.65,.72,.85]):O;const s=m==1?7:2,f=((g-t*s+hash(x,3)*5)%5+5)%5;return f<1&&x%2==(m==1?1:floor(g/2)%2)?(m==1?[.05,.35,1]:[.9,.95,1]):O}],
 ['Maison','Chaque fenêtre correspond à une pièce et s’allume avec sa lumière.',(x,y,t)=>{const c=px(MAISON,x,y);if(c=='.')return hash(x+1,y+9)>.8&&y<5?[.25,.3,.5]:[.003,.012,.06];if(c=='R')return[.6,.05,.02];if(c=='M')return[.1,.13,.24];if(c=='P')return[.28,.1,.02];const n=+c;return sin(t*.55+n*1.9)>-.25?[1,.62,.12]:[.015,.02,.05]}],
 ['Fantôme','Il regarde autour de lui et sa couleur indique si on peut te déranger : rouge en réunion, bleu quand tu es disponible.',(x,y,t)=>{if(x>7||y<1)return O;const g=y-1,col=[[1,.02,.02],[0,.6,1]][floor(t/5)%2];if(g==0&&(x<2||x>5)||g==1&&(x<1||x>6))return O;if(g==7&&(x+floor(t*3))%3==0)return O;
  const r=floor(t/2)%2;if((g==2||g==3)&&(x==1||x==2||x==5||x==6))return g==3&&(x==1+r||x==5+r)?[0,.08,1]:[.95,.95,1];return col}]]]
];
const ALL=V.flatMap(s=>s[2]);
export const FAMILLES=V.map(([nom,description,visuels])=>({nom,description,visuels}));
export default ALL;
