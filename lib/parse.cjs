const ts=require(process.argv[2]),fs=require('fs'),out=[];
const src=ts.createSourceFile(process.argv[3],fs.readFileSync(0,'utf8'),ts.ScriptTarget.Latest,true);
if(src.parseDiagnostics.length)process.exit(2);
function visit(n){let s;
 if(ts.isImportDeclaration(n)||ts.isExportDeclaration(n))s=n.moduleSpecifier;
 if(ts.isImportEqualsDeclaration(n))process.exit(2);
 if(ts.isCallExpression(n)&&(n.expression.kind===ts.SyntaxKind.ImportKeyword||n.expression.getText(src)==='require')){
  if(n.arguments.length!==1||!ts.isStringLiteral(n.arguments[0]))process.exit(2);s=n.arguments[0];
 }
 if(s){if(!ts.isStringLiteral(s))process.exit(2);if(s.text.startsWith('.'))out.push(s.text);else process.exit(2)}
 ts.forEachChild(n,visit)
}visit(src);console.log(JSON.stringify(out));