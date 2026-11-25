// A deliberately synthetic textbook page; no copyrighted page is bundled.
import { deflateSync } from 'node:zlib';
import { writeFileSync } from 'node:fs';
const w=600,h=800;
const pixels=Buffer.alloc((w*3+1)*h,255);
for(let y=0;y<h;y++)pixels[y*(w*3+1)]=0;
function rect(x,y,width,height,color=[70,78,86]){for(let row=y;row<y+height;row++)for(let col=x;col<x+width;col++)for(let k=0;k<3;k++)pixels[row*(w*3+1)+1+col*3+k]=color[k];}
rect(60,58,220,5);rect(60,75,150,3);
for(let i=0;i<11;i++)rect(60,116+i*17,440-(i%4)*26,2,[147,154,160]);
rect(90,351,420,1,[182,192,202]);rect(300,245,1,220,[182,192,202]);
for(let i=0;i<110;i++){rect(300+i,350-Math.floor(i*.7),2,2,[42,120,214]);rect(300-Math.floor(i*.4),350-i,2,2,[70,78,86]);}
rect(400,270,12,3,[42,120,214]);rect(404,270,3,12,[42,120,214]);
for(let i=0;i<12;i++)rect(60,520+i*16,430-(i%3)*40,2,[147,154,160]);
rect(294,756,12,2,[70,78,86]);
function crc32(buf){let c=0xffffffff;for(const b of buf){c^=b;for(let k=0;k<8;k++)c=(c&1)?0xedb88320^(c>>>1):c>>>1;}return (c^0xffffffff)>>>0;}
function chunk(type,data){const name=Buffer.from(type);const len=Buffer.alloc(4);len.writeUInt32BE(data.length);const crc=Buffer.alloc(4);crc.writeUInt32BE(crc32(Buffer.concat([name,data])));return Buffer.concat([len,name,data,crc]);}
const header=Buffer.alloc(13);header.writeUInt32BE(w);header.writeUInt32BE(h,4);header[8]=8;header[9]=2;
writeFileSync(new URL('../fixtures/page.png',import.meta.url),Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',header),chunk('IDAT',deflateSync(pixels)),chunk('IEND',Buffer.alloc(0))]));
