# Defect classifier evaluation (microsoft/unixcoder-base)

```
              precision    recall  f1-score   support

       clean       0.76      0.74      0.75        88
    boundary       0.79      0.92      0.85        95
design_smell       0.99      0.99      0.99        87
       logic       0.94      0.88      0.91        94
    operator       0.87      0.82      0.85       113

    accuracy                           0.87       477
   macro avg       0.87      0.87      0.87       477
weighted avg       0.87      0.87      0.87       477
```

Confusion matrix (rows=true, cols=pred):
```
[[65, 11, 0, 4, 8], [2, 87, 1, 0, 5], [1, 0, 86, 0, 0], [6, 4, 0, 83, 1], [11, 8, 0, 1, 93]]
```
