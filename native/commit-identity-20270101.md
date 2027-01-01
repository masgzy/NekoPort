# 测试分支署名更正与历史证据

2027-01-01 按维护者明确要求，仅重写 `test/native-runtime-stage1-20270101`
上 11 个占位署名提交的 author/committer，统一为
`masgzy <138441315+masgzy@users.noreply.github.com>`，并使用精确旧 HEAD 的
`--force-with-lease` 推送。各提交 tree、message、author/committer 时间均逐项保持不变。
main 仍为 `5bf62bbf637821a54e7dbbd9fdca9bc301183960`，未提交源码/index 未变。

| 原 SHA | 更正署名后的 SHA |
|---|---|
| 1fc13c66ed1105be1387e168cd518e5b4914cd98 | 5dc049bd8480b71b032baa9ea601cef3a4668a3c |
| 9fff180231a39006a5aef59c19daa0b897d25050 | 02008b7b090fd38537517428835c12cb1458e06e |
| 1167334d50f25900ebba5758a0b73b5d76b30eeb | 62089720136a78f654252f8b5aa4262fc19168f1 |
| e6bf0faa704c1b31f634198e55b664977001cedb | 84c50aa60a57ae28eef0d7a5a409e3d7d63769af |
| 741d01d453a032c58d2b9f8f99c3980bf5f8e84f | b19ba7fc3b5e5aeb70d87ef43e676ceb0b9397eb |
| bbbe3d7b10e4b8c49e6540a7175ca2f3844151a5 | 8564e858987879c14ba3b202b3c5b71115b5df1a |
| 0d252e5d4b5e74443647904909d701eba52a598b | 79331f5c30c9077d940e9ec0d6e61fdb412cccbe |
| a4e08ecc657545165c6521940d05b6ad702785b4 | 1020fe52ae200486cb1897f28ef385ed20640e00 |
| 11f1650d6406d073c6e2273e2febe96a38575579 | de29260b0ee6fb1a9ce5d7ae07f88d0296605be9 |
| fab42fbdf131ec86e819c13691e291a329ee2ee2 | 49c45361e1e279b74a6acf5f1852ff3fc8c2a11a |
| 98dffa25b61c75fdd0924b0849479d574e18e3d9 | dc4a9265d3bc861c222124801a7098c91b347551 |

此前 Actions run、artifact provenance、producer-commit 和验证文档中的原 SHA
**保留实际测试值**，不伪装为新 SHA 重新构建过。表中 tree 相同不代表可重现构建；
后续新增 Apache/PHP/MariaDB 代码须另行测试与实编。
