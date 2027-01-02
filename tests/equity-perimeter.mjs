import assert from "node:assert/strict";
import { perimeter } from "../web/app/equity.mjs";
const cells = Array.from({length:9}, (_,i)=>{
  const x=i%3, y=Math.floor(i/3);
  const ring=[[x,y],[x+1,y],[x+1,y+1],[x,y+1],[x,y]];
  return {geometry:{type:"Polygon",coordinates:[i%2 ? ring.reverse():ring]}};
});
const count=ids=>perimeter(cells,ids).features[0].geometry.coordinates.length;
assert.equal(perimeter(cells,[]).features.length,0);
assert.equal(count([0]),4);
assert.equal(count([0,1]),6);
assert.equal(count([0,4]),8);
assert.equal(count([0,1,2,3,5,6,7,8]),16);
assert.equal(count([0,1,2,3,4,5,6,7,8]),12);
