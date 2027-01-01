/** MMLab mark. Drawn with currentColor so it follows the text colour of its tile. */
export default function Logo({size=36}:{size?:number}){
 return <svg className="mm-logo-svg" width={size} height={size} viewBox="0 0 50 50" fill="currentColor" aria-hidden="true" focusable="false"><rect width="10" height="50"/><rect x="20" width="10" height="20"/><rect x="20" y="40" width="10" height="10"/><rect x="40" width="10" height="50"/></svg>;
}
