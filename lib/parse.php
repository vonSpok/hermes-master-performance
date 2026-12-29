<?php
$tokens=token_get_all(stream_get_contents(STDIN),TOKEN_PARSE);$out=[];
foreach($tokens as $i=>$t){
 if(!is_array($t)||!in_array($t[0],[T_REQUIRE,T_REQUIRE_ONCE,T_INCLUDE,T_INCLUDE_ONCE],true))continue;
 $s='';for($j=$i+1;$j<count($tokens)&&$tokens[$j]!==';';$j++){
  $v=$tokens[$j];if(is_array($v)&&in_array($v[0],[T_WHITESPACE,T_COMMENT,T_DOC_COMMENT]))continue;
  $s.=is_array($v)?$v[1]:$v;
 }
 if(!preg_match("~^(?:__DIR__\\.)?(['\"])(/?[a-zA-Z0-9_./-]+\\.php)\\1$~D",$s,$m))exit(2);
 if(str_starts_with($s,'__DIR__.')!==str_starts_with($m[2],'/'))exit(2);
 $out[]=ltrim($m[2],'/');
}echo json_encode($out);
